"""Incident hub: one entity ("incident") linking SOS, drone mission and matches.

Storage = local mirror (data/local/incidents.json, atomic writes, always works) + optional cloud (Neon).
No "Neon or local": reads merge both, writes go local first and are pushed to the cloud best-effort;
records the cloud has not accepted stay `synced: false` and a background pass pushes them later with
INSERT ... ON CONFLICT (uid) DO NOTHING (then a rev-guarded UPDATE for already known uids).

Status is monotonic (never goes back): new < assigned < searching < found < closed. `rev` grows on every
real change; re-sending identical data changes nothing.
"""

from __future__ import annotations

import json
import os
import random
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

KINDS = ("sos", "lost", "drill")
STATUSES = ("new", "assigned", "searching", "found", "closed")
_RANK = {s: i for i, s in enumerate(STATUSES)}
MUTABLE_FIELDS = ("lat", "lon", "people", "vehicle", "note", "sos_id", "mission_id", "best_match_id", "zone")
ALL_FIELDS = ("uid", "kind", "status", "rev", "created_at", "updated_at") + MUTABLE_FIELDS
UID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
_B36 = "0123456789abcdefghijklmnopqrstuvwxyz"

INCIDENTS_DDL = """
CREATE TABLE IF NOT EXISTS incidents (
    uid TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'new',
    rev INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    lat DOUBLE PRECISION,
    lon DOUBLE PRECISION,
    people INTEGER,
    vehicle TEXT,
    note TEXT,
    sos_id BIGINT,
    mission_id BIGINT,
    best_match_id BIGINT,
    zone JSONB
);
"""


# --------------------------------------------------------------------------- helpers
def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def to_utc_iso(v: Any) -> Any:
    if isinstance(v, datetime):
        if v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        return v.astimezone(timezone.utc).isoformat(timespec="seconds")
    return v


def _b36(n: int) -> str:
    out = ""
    while n:
        n, r = divmod(n, 36)
        out = _B36[r] + out
    return out or "0"


def new_uid() -> str:
    """inc_<base36 ms time>_<4 random base36 chars>  (same shape the browser generates)."""
    return "inc_%s_%s" % (_b36(int(time.time() * 1000)), "".join(random.choice(_B36) for _ in range(4)))


def valid_uid(uid: Any) -> bool:
    return isinstance(uid, str) and bool(UID_RE.match(uid))


def status_rank(s: Optional[str]) -> int:
    return _RANK.get(s or "", -1)


def public_view(rec: Dict[str, Any]) -> Dict[str, Any]:
    """What a tourist may see about their own incident: status only, no coordinates / notes."""
    return {k: rec.get(k) for k in ("uid", "kind", "status", "rev", "created_at", "updated_at")}


def full_view(rec: Dict[str, Any]) -> Dict[str, Any]:
    return {k: rec.get(k) for k in ALL_FIELDS}


def _ts_epoch(v: Any) -> float:
    s = str(v or "").strip()
    if not s:
        return 0.0
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


def merge_records(a: Optional[Dict[str, Any]], b: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Two replicas of the same uid -> one: higher rev wins, status is the furthest one, rev/updated_at the max."""
    if a is None or b is None:
        return a or b
    base, other = (a, b) if int(a.get("rev") or 0) >= int(b.get("rev") or 0) else (b, a)
    out = dict(base)
    if status_rank(other.get("status")) > status_rank(out.get("status")):
        out["status"] = other["status"]
    out["rev"] = max(int(a.get("rev") or 0), int(b.get("rev") or 0))
    ua, ub = str(a.get("updated_at") or ""), str(b.get("updated_at") or "")
    out["updated_at"] = ua if _ts_epoch(ua) >= _ts_epoch(ub) else ub
    for f in MUTABLE_FIELDS:
        if out.get(f) is None and other.get(f) is not None:
            out[f] = other[f]
    return out


# --------------------------------------------------------------------------- store
class IncidentStore:
    """Local JSON mirror + optional cloud.

    `cloud` is duck-typed (so tests can pass a fake):
        fetch_all() -> list[dict]       get(uid) -> dict | None       push(rec) -> bool
    Any exception from the cloud is swallowed: the store never fails because the cloud is down.
    """

    def __init__(self, path: Path, cloud: Any = None) -> None:
        self.path = Path(path)
        self.cloud = cloud
        self._lock = threading.RLock()

    # ---- local file
    def _read(self) -> Dict[str, Dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _write(self, data: Dict[str, Dict[str, Any]], retries: int = 5) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f"{self.path.stem}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        last: Optional[Exception] = None
        for i in range(retries):
            try:
                os.replace(tmp, self.path)
                return
            except PermissionError as exc:
                last = exc
                time.sleep(0.05 * (i + 1))
        try:
            tmp.unlink()
        except OSError:
            pass
        raise last  # type: ignore[misc]

    # ---- cloud (never raises)
    def _cloud_get(self, uid: str) -> Optional[Dict[str, Any]]:
        if self.cloud is None:
            return None
        try:
            r = self.cloud.get(uid)
            return self._norm_cloud(r) if r else None
        except Exception:
            return None

    def _cloud_all(self) -> List[Dict[str, Any]]:
        if self.cloud is None:
            return []
        try:
            return [self._norm_cloud(r) for r in (self.cloud.fetch_all() or [])]
        except Exception:
            return []

    @staticmethod
    def _norm_cloud(r: Dict[str, Any]) -> Dict[str, Any]:
        out = {k: r.get(k) for k in ALL_FIELDS}
        out["created_at"] = to_utc_iso(out["created_at"])
        out["updated_at"] = to_utc_iso(out["updated_at"])
        out["rev"] = int(out.get("rev") or 1)
        out["synced"] = True
        return out

    def _push(self, rec: Dict[str, Any]) -> None:
        """Best-effort push outside the lock; mark synced only if the record has not changed meanwhile."""
        if self.cloud is None:
            return
        try:
            ok = bool(self.cloud.push(full_view(rec)))
        except Exception:
            ok = False
        if ok:
            with self._lock:
                data = self._read()
                cur = data.get(rec["uid"])
                if cur is not None and int(cur.get("rev") or 0) == int(rec.get("rev") or 0) and not cur.get("synced"):
                    cur["synced"] = True
                    self._write(data)

    # ---- public API
    def get(self, uid: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            local = self._read().get(uid)
        cloud = self._cloud_get(uid)
        return merge_records(local, cloud)

    def list(self, limit: int = 200) -> List[Dict[str, Any]]:
        by: Dict[str, Dict[str, Any]] = {}
        for r in self._cloud_all():
            if r.get("uid"):
                by[r["uid"]] = r
        with self._lock:
            local = self._read()
        for uid, r in local.items():
            by[uid] = merge_records(r, by.get(uid))  # type: ignore[assignment]
        out = sorted(by.values(), key=lambda r: (_ts_epoch(r.get("created_at")), str(r.get("created_at") or "")), reverse=True)
        return out[:limit]

    def create(self, uid: Optional[str] = None, kind: str = "lost", **fields: Any) -> Tuple[Dict[str, Any], bool]:
        """Idempotent by uid. Returns (record, created). Existing record: only empty fields get filled."""
        if kind not in KINDS:
            raise ValueError("invalid_kind")
        uid = uid or new_uid()
        if not valid_uid(uid):
            raise ValueError("bad_uid")
        clean = {k: fields[k] for k in MUTABLE_FIELDS if fields.get(k) is not None}
        adopted = None
        with self._lock:
            data = self._read()
            if uid not in data:
                adopted = self._cloud_get(uid)   # another replica already has it -> adopt, do not duplicate
            existing = data.get(uid) or adopted
            if existing is not None:
                rec = dict(existing)
                filled = False
                for k, v in clean.items():
                    if rec.get(k) is None:
                        rec[k] = v
                        filled = True
                if filled:
                    rec["rev"] = int(rec.get("rev") or 1) + 1
                    rec["updated_at"] = now_iso()
                    rec["synced"] = False
                if filled or uid not in data:
                    data[uid] = rec
                    self._write(data)
                created = False
            else:
                ts = now_iso()
                rec = {"uid": uid, "kind": kind, "status": "new", "rev": 1, "created_at": ts, "updated_at": ts,
                       "synced": False}
                for k in MUTABLE_FIELDS:
                    rec[k] = clean.get(k)
                data[uid] = rec
                self._write(data)
                created = True
        if not rec.get("synced"):
            self._push(rec)
        return self._strip(rec), created

    def update(self, uid: str, status: Optional[str] = None, **fields: Any) -> Tuple[Optional[Dict[str, Any]], bool]:
        """Forward-only status + field changes in ONE rev bump. Returns (record | None, changed)."""
        if status is not None and status not in STATUSES:
            raise ValueError("invalid_status")
        with self._lock:
            data = self._read()
            rec = data.get(uid)
            if rec is None:
                adopted = self._cloud_get(uid)
                if adopted is None:
                    return None, False
                rec = adopted
            before = dict(rec)
            rec = dict(rec)
            if status is not None and status_rank(status) > status_rank(rec.get("status")):
                rec["status"] = status
            for k in MUTABLE_FIELDS:
                if k in fields and fields[k] is not None and fields[k] != rec.get(k):
                    rec[k] = fields[k]
            changed = any(rec.get(k) != before.get(k) for k in ("status",) + MUTABLE_FIELDS)
            if changed:
                rec["rev"] = int(before.get("rev") or 1) + 1
                rec["updated_at"] = now_iso()
                rec["synced"] = False
                data[uid] = rec
                self._write(data)
            elif uid not in data:
                data[uid] = rec
                self._write(data)
        if changed:
            self._push(rec)
        return self._strip(rec), changed

    def set_status(self, uid: str, status: str) -> Tuple[Optional[Dict[str, Any]], bool]:
        return self.update(uid, status=status)

    def sync_pending(self) -> int:
        """Push every record with synced == False. Returns how many the cloud accepted."""
        if self.cloud is None:
            return 0
        with self._lock:
            pending = [dict(r) for r in self._read().values() if not r.get("synced")]
        done = 0
        for rec in pending:
            try:
                ok = bool(self.cloud.push(full_view(rec)))
            except Exception:
                ok = False
                break          # cloud is down: no point trying the rest
            if ok:
                done += 1
                with self._lock:
                    data = self._read()
                    cur = data.get(rec["uid"])
                    if cur is not None and int(cur.get("rev") or 0) == int(rec.get("rev") or 0):
                        cur["synced"] = True
                        self._write(data)
        return done

    @staticmethod
    def _strip(rec: Dict[str, Any]) -> Dict[str, Any]:
        return {k: v for k, v in rec.items() if k != "synced"}


# --------------------------------------------------------------------------- Neon backend
class NeonIncidents:
    """psycopg2 backend for IncidentStore. `connect()` must return a ready connection (tables ensured)
    with a connect timeout (5 s) or raise; it is also where a failure back-off lives."""

    COLS = ("uid", "kind", "status", "rev", "created_at", "updated_at", "lat", "lon", "people", "vehicle",
            "note", "sos_id", "mission_id", "best_match_id", "zone")

    def __init__(self, connect: Callable[[], Any]) -> None:
        self._connect = connect

    def fetch_all(self, limit: int = 500) -> List[Dict[str, Any]]:
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT %s FROM incidents ORDER BY created_at DESC LIMIT %%s;" % ", ".join(self.COLS), (limit,))
                return [dict(zip(self.COLS, row)) for row in cur.fetchall()]
        finally:
            conn.close()

    def get(self, uid: str) -> Optional[Dict[str, Any]]:
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT %s FROM incidents WHERE uid = %%s;" % ", ".join(self.COLS), (uid,))
                row = cur.fetchone()
                return dict(zip(self.COLS, row)) if row else None
        finally:
            conn.close()

    def push(self, rec: Dict[str, Any]) -> bool:
        import psycopg2.extras  # only when a real Neon is configured

        conn = self._connect()
        try:
            zone = psycopg2.extras.Json(rec["zone"]) if rec.get("zone") is not None else None
            vals = tuple(zone if c == "zone" else rec.get(c) for c in self.COLS)
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO incidents (%s) VALUES (%s) ON CONFLICT (uid) DO NOTHING;"
                    % (", ".join(self.COLS), ", ".join(["%s"] * len(self.COLS))),
                    vals,
                )
                if cur.rowcount == 0:
                    # uid already known to the cloud: bring it forward only if ours is newer
                    cur.execute(
                        """
                        UPDATE incidents SET
                            status = CASE WHEN array_position(ARRAY['new','assigned','searching','found','closed'], status)
                                               <= array_position(ARRAY['new','assigned','searching','found','closed'], %s)
                                          THEN %s ELSE status END,
                            rev = %s, updated_at = %s,
                            lat = COALESCE(lat, %s), lon = COALESCE(lon, %s),
                            people = COALESCE(people, %s), vehicle = COALESCE(vehicle, %s), note = COALESCE(note, %s),
                            sos_id = COALESCE(sos_id, %s), mission_id = COALESCE(mission_id, %s),
                            best_match_id = COALESCE(best_match_id, %s), zone = COALESCE(%s, zone)
                        WHERE uid = %s AND rev < %s;
                        """,
                        (rec["status"], rec["status"], rec["rev"], rec["updated_at"], rec.get("lat"), rec.get("lon"),
                         rec.get("people"), rec.get("vehicle"), rec.get("note"), rec.get("sos_id"),
                         rec.get("mission_id"), rec.get("best_match_id"), zone, rec["uid"], rec["rev"]),
                    )
            conn.commit()
            return True
        finally:
            conn.close()
