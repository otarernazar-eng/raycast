"""Чистая логика модуля esp32_cam_usb (без сети, Tk, ultralytics, serial, winsound).

Вынесена отдельно, чтобы её можно было проверять pytest-ом на любой машине:
время (UTC), uid находки, отметки ячеек, классификация координат, дедуп,
очередь кандидатов, атомарная запись alerts.json, маскирование секретов,
проверка токена смены (HMAC) и фоновый исполнитель доставки.
"""

from __future__ import annotations

import base64
import binascii
import collections
import hashlib
import hmac
import json
import os
import queue
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Deque, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlparse

BASE_DIR = Path(__file__).parent
ALERTS_FILE = BASE_DIR / "alerts.json"
CANDIDATES_FILE = BASE_DIR / "candidates.jsonl"
ACTIVE_CELLS_FILE = BASE_DIR / "active_cells.json"
ACTIVE_MISSION_FILE = BASE_DIR / "active_mission.json"

CELL_MAX_AGE_S = 600.0  # отметка ячейки считается свежей 10 минут
DEDUP_WINDOW_S = 60.0
DEFAULT_AI_COOLDOWN_S = 1.5
CANDIDATE_QUEUE_SIZE = 3


# --------------------------------------------------------------------------- время

def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(dt: Optional[datetime] = None) -> str:
    """ISO 8601 с явным смещением: 2026-12-01T10:15:30+00:00. Наивное dt считается локальным."""
    if dt is None:
        dt = utc_now()
    if dt.tzinfo is None:
        dt = dt.astimezone()  # наивное = локальное время машины
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse_iso(text: Any, now: Optional[datetime] = None, max_future_s: float = 120.0) -> Optional[datetime]:
    """Разбор ISO-времени в aware-datetime. Строка с 'Z'/смещением однозначна.

    Наивная строка неоднозначна (бэкенд мог записать UTC или локальное UTC+5):
    пробуем UTC, и если получается «из будущего» дальше max_future_s, пробуем локальное время машины.
    """
    if not isinstance(text, str) or not text.strip():
        return None
    s = text.strip()
    if s.endswith(("Z", "z")):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc)
    ref = now or utc_now()
    as_utc = dt.replace(tzinfo=timezone.utc)
    if (as_utc - ref).total_seconds() <= max_future_s:
        return as_utc
    return dt.astimezone().astimezone(timezone.utc)


def make_uid(now: Optional[datetime] = None, rand_hex: Optional[str] = None) -> str:
    """m_<utc yyyymmddHHMMSS>_<4 hex>."""
    now = (now or utc_now()).astimezone(timezone.utc)
    return f"m_{now:%Y%m%d%H%M%S}_{rand_hex if rand_hex is not None else secrets.token_hex(2)}"


# --------------------------------------------------------------------------- секреты

_SECRET_ENV_NAMES = (
    "TELEGRAM_BOT_TOKEN",
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "DATABASE_URL",
    "DATABASE_URL_UNPOOLED",
    "WEBHOOK_URL",
)
_RE_BOT_URL = re.compile(r"bot\d{5,}:[A-Za-z0-9_\-]{10,}")
_RE_BARE_TOKEN = re.compile(r"\b\d{6,}:[A-Za-z0-9_\-]{25,}")
_RE_QUERY_KEY = re.compile(r"(?i)([?&](?:key|api_key|apikey|token|access_token)=)[^&\s'\"<>]+")
_RE_PASSWORD_KV = re.compile(r"(?i)(password\s*=\s*)[^\s&'\"]+")
_RE_URL_CREDS = re.compile(r"(://[^:/@\s]+:)[^@\s/]+(@)")
_RE_BEARER = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{8,}")
MASK = "***"


def _secret_values(extra: Iterable[Optional[str]] = ()) -> List[str]:
    vals: List[str] = []
    for name in _SECRET_ENV_NAMES:
        v = (os.environ.get(name) or "").strip()
        if not v:
            continue
        vals.append(v)
        if "://" in v:
            try:
                pw = urlparse(v).password
            except ValueError:
                pw = None
            if pw:
                vals.append(pw)
    for v in extra:
        v = (v or "").strip()
        if v:
            vals.append(v)
    uniq = {v for v in vals if len(v) >= 4}
    return sorted(uniq, key=len, reverse=True)  # сначала длинные


def redact(text: Any, extra: Iterable[Optional[str]] = ()) -> str:
    """Маскирует токены/ключи/пароли в тексте ошибки перед записью в delivery, лог, webhook."""
    s = str(text)
    for v in _secret_values(extra):
        s = s.replace(v, MASK)
    s = _RE_BOT_URL.sub("bot" + MASK, s)
    s = _RE_BARE_TOKEN.sub(MASK, s)
    s = _RE_QUERY_KEY.sub(lambda m: m.group(1) + MASK, s)
    s = _RE_PASSWORD_KV.sub(lambda m: m.group(1) + MASK, s)
    s = _RE_URL_CREDS.sub(lambda m: m.group(1) + MASK + m.group(2), s)
    s = _RE_BEARER.sub(lambda m: m.group(1) + MASK, s)
    return s


# --------------------------------------------------------------------------- файлы

def read_json_file(path: Path) -> Optional[Any]:
    """Читает JSON; при отсутствии/порче возвращает None (никогда не бросает)."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


def atomic_write_text(path: Path, text: str, retries: int = 5) -> None:
    path = Path(path)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    last: Optional[Exception] = None
    for i in range(retries):
        try:
            os.replace(tmp, path)
            return
        except PermissionError as exc:  # Windows: читатель держит файл открытым
            last = exc
            time.sleep(0.05 * (i + 1))
    try:
        tmp.unlink()
    except OSError:
        pass
    raise last  # type: ignore[misc]


def atomic_write_json(path: Path, data: Any) -> None:
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2))


class JsonListStore:
    """Список записей в JSON-файле: потокобезопасно, запись атомарна (tmp + os.replace).

    Битый файл не затирается молча: он переименовывается в *.corrupt-<время>, начинается новый список.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def _load(self) -> List[dict]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
            raise ValueError("не список")
        except Exception:
            try:
                bak = self.path.with_name(f"{self.path.name}.corrupt-{int(time.time())}")
                os.replace(self.path, bak)
            except OSError:
                pass
            return []

    def append(self, record: dict) -> None:
        with self._lock:
            items = self._load()
            items.append(record)
            atomic_write_json(self.path, items)

    def update(self, uid: str, fields: dict) -> bool:
        with self._lock:
            items = self._load()
            for it in reversed(items):
                if isinstance(it, dict) and it.get("uid") == uid:
                    it.update(fields)
                    atomic_write_json(self.path, items)
                    return True
        return False

    def read_all(self) -> List[dict]:
        with self._lock:
            return self._load()


_jsonl_lock = threading.Lock()


def append_jsonl(path: Path, record: dict) -> None:
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with _jsonl_lock:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)


# --------------------------------------------------------------------------- ячейки и координаты

def current_cell(doc: Any, now: Optional[datetime] = None, max_age_s: float = CELL_MAX_AGE_S) -> Optional[dict]:
    """Свежая отметка текущей ячейки из active_cells.json: {"cell_id","marked_at","state"} или None."""
    if not isinstance(doc, dict):
        return None
    cur = doc.get("current")
    if not isinstance(cur, dict):
        return None
    cell_id = cur.get("cell_id")
    if not isinstance(cell_id, str) or not cell_id.strip():
        return None
    now = now or utc_now()
    marked = parse_iso(cur.get("marked_at"), now)
    if marked is None:
        return None
    age = (now - marked).total_seconds()
    if age > max_age_s or age < -120.0:
        return None
    return {"cell_id": cell_id.strip(), "marked_at": iso_utc(marked), "state": cur.get("state")}


def read_current_cell(path: Path = ACTIVE_CELLS_FILE, now: Optional[datetime] = None) -> Optional[dict]:
    return current_cell(read_json_file(path), now)


def _same_point(a: Optional[Tuple[float, float]], b: Optional[Tuple[float, float]], eps: float = 1e-5) -> bool:
    if a is None or b is None:
        return False
    return abs(a[0] - b[0]) <= eps and abs(a[1] - b[1]) <= eps


def classify_loc_kind(
    cell_id: Optional[str],
    coords: Tuple[float, float],
    mission_target: Optional[Tuple[float, float]] = None,
    ip_coords: Optional[Tuple[float, float]] = None,
) -> str:
    """'cell' | 'sector_center' | 'ip_stub' | 'unknown'."""
    if cell_id:
        return "cell"
    if _same_point(coords, mission_target):
        return "sector_center"
    if _same_point(coords, ip_coords):
        return "ip_stub"
    return "unknown"


def mission_target_coords(mission: Any) -> Optional[Tuple[float, float]]:
    if not isinstance(mission, dict):
        return None
    try:
        lat, lon = mission.get("target_lat"), mission.get("target_lon")
        if lat is None or lon is None:
            return None
        return float(lat), float(lon)
    except (TypeError, ValueError):
        return None


def incident_uid_from(mission: Any, cells_doc: Any = None) -> Optional[str]:
    for doc in (mission, cells_doc):
        if isinstance(doc, dict):
            v = doc.get("incident_uid")
            if isinstance(v, str) and v.strip():
                return v.strip()
    return None


# --------------------------------------------------------------------------- записи

def build_alert_record(
    *,
    uid: str,
    detected_at: str,
    description: str,
    confidence: int,
    reason: str,
    provider: str,
    lat: float,
    lon: float,
    bbox: Tuple[int, int, int, int],
    photo_path: Any,
    incident_uid: Optional[str] = None,
    cell_id: Optional[str] = None,
    cell_marked_at: Optional[str] = None,
    loc_kind: str = "unknown",
) -> dict:
    """Запись alerts.json: прежний формат + uid/incident_uid/cell_id/cell_marked_at/loc_kind.

    lat/lon остаются для совместимости, но это ТОЧКА ПОИСКА/ячейка, а не GPS дрона.
    """
    x1, y1, x2, y2 = bbox
    maps_url = f"https://maps.google.com/?q={lat:.6f},{lon:.6f}"
    return {
        "uid": uid,
        "incident_uid": incident_uid,
        "timestamp": detected_at,  # поле читает safetrip_app/main.py
        "detected_at": detected_at,
        "description": description,
        "confidence": confidence,
        "reason": reason,
        "provider": provider,
        "coordinates": {
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "maps_url": maps_url,
            "location_is_estimate": True,
        },
        "location_is_estimate": True,
        "loc_kind": loc_kind,
        "cell_id": cell_id,
        "cell_marked_at": cell_marked_at,
        "frame_bbox": {"x1": x1, "y1": y1, "x2": x2, "y2": y2, "center": [(x1 + x2) // 2, (y1 + y2) // 2]},
        "photo_path": str(photo_path),
        "delivery": [],
    }


def build_candidate_record(
    *,
    detected_at: str,
    description: str,
    yolo_conf: float,
    bbox: Tuple[int, int, int, int],
    photo_path: Any,
    provider: str,
    ai_confidence: int,
    reason: str,
    cell_id: Optional[str],
    cell_marked_at: Optional[str],
    incident_uid: Optional[str],
) -> dict:
    return {
        "status": "candidate",
        "detected_at": detected_at,
        "description": description,
        "provider": provider,
        "yolo_conf": round(float(yolo_conf), 3),
        "ai_confidence": ai_confidence,
        "reason": reason,
        "bbox": list(bbox),
        "photo_path": str(photo_path),
        "cell_id": cell_id,
        "cell_marked_at": cell_marked_at,
        "incident_uid": incident_uid,
    }


def is_offline_provider(provider: str) -> bool:
    return str(provider or "").lower().startswith("offline")


# --------------------------------------------------------------------------- дедуп и очередь

def norm_desc(text: str) -> str:
    return " ".join(str(text or "").lower().split())


class DedupWindow:
    """Одна и та же находка (ячейка + описание) не пишется повторно в течение window_s."""

    def __init__(self, window_s: float = DEDUP_WINDOW_S) -> None:
        self.window_s = window_s
        self._seen: Dict[Tuple[Optional[str], str], float] = {}
        self._lock = threading.Lock()

    def check_and_mark(self, cell_id: Optional[str], description: str, now: float) -> bool:
        """True, если это дубль (в окне уже была такая находка). Иначе регистрирует и даёт False."""
        key = (cell_id, norm_desc(description))
        with self._lock:
            for k in [k for k, t in self._seen.items() if now - t > self.window_s]:
                del self._seen[k]
            if key in self._seen:
                return True
            self._seen[key] = now
            return False


class LatestQueue:
    """Очередь кандидатов фиксированного размера: новый вытесняет самый старый."""

    def __init__(self, maxsize: int = CANDIDATE_QUEUE_SIZE) -> None:
        self.maxsize = max(1, maxsize)
        self._items: Deque[Any] = collections.deque()
        self._cond = threading.Condition()
        self.dropped = 0

    def put(self, item: Any) -> Optional[Any]:
        """Кладёт item; возвращает вытесненный (самый старый) или None."""
        with self._cond:
            evicted = None
            if len(self._items) >= self.maxsize:
                evicted = self._items.popleft()
                self.dropped += 1
            self._items.append(item)
            self._cond.notify()
            return evicted

    def get(self, timeout: Optional[float] = None) -> Any:
        with self._cond:
            if not self._items:
                self._cond.wait(timeout)
            if not self._items:
                raise queue.Empty
            return self._items.popleft()

    def qsize(self) -> int:
        with self._cond:
            return len(self._items)


class BackgroundWorker:
    """Одна рабочая нить с очередью: сетевая доставка не тормозит цикл детекции."""

    def __init__(self, name: str = "delivery", maxsize: int = 200,
                 on_idle: Optional[Callable[[], None]] = None, idle_interval: float = 30.0) -> None:
        self._q: "queue.Queue[Callable[[], None]]" = queue.Queue(maxsize=maxsize)
        self._on_idle = on_idle
        self._idle_interval = idle_interval
        self._stop = threading.Event()
        self.errors: List[str] = []
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._thread.start()

    def submit(self, job: Callable[[], None]) -> bool:
        try:
            self._q.put_nowait(job)
            return True
        except queue.Full:
            return False

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                job = self._q.get(timeout=self._idle_interval)
            except queue.Empty:
                if self._on_idle:
                    self._safe(self._on_idle)
                continue
            try:
                self._safe(job)
            finally:
                self._q.task_done()

    def _safe(self, fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception as exc:  # воркер не должен умирать
            self.errors.append(redact(exc))

    def join(self) -> None:
        self._q.join()

    def stop(self) -> None:
        self._stop.set()


# --------------------------------------------------------------------------- токен смены (HMAC)

def _b64url_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def verify_token(token: Any, secret: Any, now: Optional[float] = None) -> Optional[dict]:
    """Проверка токена смены: base64url(payload_json) + '.' + hex(hmac_sha256(secret, payload_b64)).

    payload = {"role": "rescuer", "exp": unix_ts}. Возвращает payload или None. Чистая функция.
    """
    if not isinstance(token, str) or not secret:
        return None
    if isinstance(secret, str):
        secret = secret.encode("utf-8")
    payload_b64, sep, sig = token.strip().rpartition(".")
    if not sep or not payload_b64 or not sig:
        return None
    expected = hmac.new(secret, payload_b64.encode("ascii", "ignore"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig.strip().lower()):
        return None
    try:
        payload = json.loads(_b64url_decode(payload_b64))
    except (ValueError, binascii.Error, UnicodeDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("role") != "rescuer":
        return None
    exp = payload.get("exp")
    if isinstance(exp, bool) or not isinstance(exp, (int, float)):
        return None
    if (time.time() if now is None else now) >= exp:
        return None
    return payload


def make_token(secret: str, exp: float, role: str = "rescuer") -> str:
    """Выпуск токена (для тестов/демо; в бою токен выдаёт бэкенд)."""
    payload = base64.urlsafe_b64encode(
        json.dumps({"role": role, "exp": int(exp)}, separators=(",", ":")).encode()
    ).decode().rstrip("=")
    sig = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


LOCAL_HOSTS = frozenset({"127.0.0.1", "::1"})


def authorize_delete(token: Optional[str], secret: Optional[str], client_host: Optional[str],
                     now: Optional[float] = None) -> Tuple[bool, str]:
    """Доступ к DELETE в дашборде. Есть секрет: нужен валидный токен. Нет секрета (демо): только с 127.0.0.1."""
    secret = (secret or "").strip()
    if secret:
        if verify_token(token, secret, now) is not None:
            return True, "token_ok"
        return False, "invalid_or_expired_token"
    if (client_host or "") in LOCAL_HOSTS:
        return True, "demo_local"
    return False, "demo_mode_local_only"


def dashboard_port(env: Optional[dict] = None, default: int = 8081) -> int:
    raw = (env if env is not None else os.environ).get("DASHBOARD_PORT", "")
    try:
        p = int(str(raw).strip())
    except ValueError:
        return default
    return p if 1 <= p <= 65535 else default
