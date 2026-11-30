from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Callable, Optional, Tuple

import requests

import db
from core import (
    ALERTS_FILE,
    BackgroundWorker,
    JsonListStore,
    build_alert_record,
    iso_utc,
    make_uid,
    redact,
)

try:  # winsound есть только в Windows; без него просто нет звука
    import winsound
except ImportError:  # pragma: no cover
    winsound = None  # type: ignore[assignment]

BASE_DIR = Path(__file__).parent
_store = JsonListStore(ALERTS_FILE)
_pending_neon: list[dict] = []  # находки, не дошедшие до Neon (офлайн); повтор идемпотентен по uid
_pending_lock = threading.Lock()
MAX_PENDING = 50


def detect_approx_gps() -> Tuple[float, float, str]:
    """Try to get approximate lat/lon from IP geolocation; fallback to Almaty."""
    try:
        r = requests.get("http://ip-api.com/json/?fields=status,lat,lon,city", timeout=3)
        if r.status_code == 200:
            data = r.json()
            if data.get("status") == "success":
                return float(data["lat"]), float(data["lon"]), str(data.get("city", "IP-GPS"))
    except Exception:
        pass
    return 43.238949, 76.889709, "Default"


def play_alert_sound() -> None:
    def _beep() -> None:
        if winsound is None:
            return
        try:
            for freq in (880, 1175, 1568):
                winsound.Beep(freq, 140)
        except Exception:
            pass

    threading.Thread(target=_beep, daemon=True).start()


_worker: Optional[BackgroundWorker] = None
_worker_lock = threading.Lock()


def _get_worker() -> BackgroundWorker:
    global _worker
    with _worker_lock:
        if _worker is None:
            _worker = BackgroundWorker("delivery", on_idle=_flush_pending_neon, idle_interval=30.0)
        return _worker


def _neon_save(job: dict) -> int:
    return db.save_match_to_neon(**job)


def _flush_pending_neon() -> None:
    """Повторная отправка в Neon находок, записанных без связи. Идемпотентно (ON CONFLICT (uid))."""
    with _pending_lock:
        jobs = list(_pending_neon)
    for job in jobs:
        try:
            row_id = _neon_save(job)
        except Exception:
            return  # связи по-прежнему нет, попробуем позже
        with _pending_lock:
            if job in _pending_neon:
                _pending_neon.remove(job)
        _store.update(job["uid"], {"neon_id": row_id, "delivery": _mark_neon(_store_delivery(job["uid"]), f"neon_db:ok(id={row_id},retry)")})


def _store_delivery(uid: str) -> list:
    for it in _store.read_all():
        if it.get("uid") == uid:
            return list(it.get("delivery") or [])
    return []


def _mark_neon(delivery: list, entry: str) -> list:
    return [d for d in delivery if not str(d).startswith("neon_db:")] + [entry]


def _deliver(
    record: dict,
    *,
    neon_job: dict,
    photo_path: Path,
    tg_token: str,
    tg_chat: str,
    wh_url: str,
    on_done: Optional[Callable[[dict], None]],
) -> None:
    """Выполняется в фоновой нити: Neon -> Telegram -> webhook. Ошибки маскируются redact()."""
    secrets_extra = (tg_token, wh_url)
    rec = dict(record)
    delivery: list = ["alerts.json"]

    try:
        row_id = _neon_save(neon_job)
        rec["neon_id"] = row_id
        delivery.append(f"neon_db:ok(id={row_id})")
    except Exception as exc:
        delivery.append(f"neon_db:err({redact(exc, secrets_extra)})")
        with _pending_lock:
            if len(_pending_neon) < MAX_PENDING:
                _pending_neon.append(neon_job)

    if tg_token and tg_chat:
        lat, lon = rec["coordinates"]["lat"], rec["coordinates"]["lon"]
        cell = f" | ячейка {rec['cell_id']}" if rec.get("cell_id") else ""
        caption = (
            f"🚨 ЧЕЛОВЕК НАЙДЕН ({rec['confidence']}%)\n"
            f"Запрос: {rec['description']}\n"
            f"ИИ ({rec['provider']}): {rec['reason']}\n"
            f"📍 Точка поиска (оценка, не GPS дрона{cell}): {lat:.6f}, {lon:.6f}\n"
            f"🗺 Карта: {rec['coordinates']['maps_url']}\n"
            f"🕒 Время (UTC): {rec['detected_at']}"
        )
        try:
            with photo_path.open("rb") as f:
                resp = requests.post(
                    f"https://api.telegram.org/bot{tg_token}/sendPhoto",
                    data={"chat_id": tg_chat, "caption": caption},
                    files={"photo": f},
                    timeout=(5, 15),
                )
            delivery.append("telegram:ok" if resp.status_code == 200 else f"telegram:err({resp.status_code})")
        except Exception as exc:
            delivery.append(f"telegram:err({redact(exc, secrets_extra)})")

    if wh_url:
        rec["delivery"] = list(delivery)
        try:
            resp = requests.post(wh_url, json=rec, timeout=(5, 10))
            delivery.append(f"webhook:{resp.status_code}")
        except Exception as exc:
            delivery.append(f"webhook:err({redact(exc, secrets_extra)})")

    rec["delivery"] = delivery
    fields = {"delivery": delivery}
    if "neon_id" in rec:
        fields["neon_id"] = rec["neon_id"]
    _store.update(rec["uid"], fields)
    if on_done is not None:
        try:
            on_done(rec)
        except Exception:
            pass


def send_match_alert(
    *,
    description: str,
    confidence: int,
    reason: str,
    provider: str,
    lat: float,
    lon: float,
    bbox: Tuple[int, int, int, int],
    photo_path: Path,
    telegram_token: Optional[str] = None,
    telegram_chat_id: Optional[str] = None,
    webhook_url: Optional[str] = None,
    uid: Optional[str] = None,
    detected_at: Optional[str] = None,
    incident_uid: Optional[str] = None,
    cell_id: Optional[str] = None,
    cell_marked_at: Optional[str] = None,
    loc_kind: str = "unknown",
    on_done: Optional[Callable[[dict], None]] = None,
) -> dict[str, Any]:
    """Пишет alerts.json СРАЗУ (атомарно) и возвращает запись; Neon/Telegram/webhook идут в фоне.

    После завершения доставки запись в alerts.json дополняется (delivery, neon_id) и вызывается on_done(record).
    """
    uid = uid or make_uid()
    detected_at = detected_at or iso_utc()
    record = build_alert_record(
        uid=uid,
        detected_at=detected_at,
        description=description,
        confidence=confidence,
        reason=reason,
        provider=provider,
        lat=lat,
        lon=lon,
        bbox=bbox,
        photo_path=photo_path,
        incident_uid=incident_uid,
        cell_id=cell_id,
        cell_marked_at=cell_marked_at,
        loc_kind=loc_kind,
    )
    record["delivery"] = ["alerts.json", "queued"]
    _store.append(record)
    play_alert_sound()

    neon_job = dict(
        detected_at=detected_at,
        description=description,
        confidence=confidence,
        reason=reason,
        provider=provider,
        lat=lat,
        lon=lon,
        maps_url=record["coordinates"]["maps_url"],
        bbox=bbox,
        photo_path=photo_path,
        uid=uid,
        incident_uid=incident_uid,
        cell_id=cell_id,
        loc_kind=loc_kind,
        cell_marked_at=cell_marked_at,
    )
    tg_token = (telegram_token or os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    tg_chat = (telegram_chat_id or os.getenv("TELEGRAM_CHAT_ID") or "").strip()
    wh_url = (webhook_url or os.getenv("WEBHOOK_URL") or "").strip()

    submitted = _get_worker().submit(
        lambda: _deliver(
            record,
            neon_job=neon_job,
            photo_path=photo_path,
            tg_token=tg_token,
            tg_chat=tg_chat,
            wh_url=wh_url,
            on_done=on_done,
        )
    )
    if not submitted:
        record["delivery"].append("queue_full")
    return record
