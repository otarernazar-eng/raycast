"""SafeTrip Mangystau — offline web app (phone-style UI) on top of the `safetrip` engine.

Run:  python main.py   ->  http://127.0.0.1:8000     (no internet needed once tiles are cached)
"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import mimetypes
import os
import re
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, Field

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

from safetrip import auth, cells as cellslib  # noqa: E402
from safetrip.assess import DISCLAIMER, Mitigations, assess_trip  # noqa: E402
from safetrip.geo import Graph  # noqa: E402
from safetrip.incidents import (  # noqa: E402
    INCIDENTS_DDL, STATUSES as INCIDENT_STATUSES, IncidentStore, NeonIncidents, new_uid, public_view, full_view,
    valid_uid,
)
from safetrip.kb import DATA_DIR, KnowledgeBase  # noqa: E402
from safetrip.qa import Assistant, _classify_all, resolve_source  # noqa: E402
from safetrip.slm import get_local_slm  # noqa: E402
from safetrip.sos import load_checkin, make_sos  # noqa: E402
from safetrip.sun import TZ_LOCAL  # noqa: E402
from safetrip.weather import fetch_weather  # noqa: E402

STATIC = BASE / "static"
TILES = STATIC / "tiles"
LOCAL_TILES = DATA_DIR / "local" / "tiles_cache"
ESP32_DIR = BASE.parent / "esp32_cam_usb"
ACTIVE_MISSION_FILE = ESP32_DIR / "active_mission.json"
ACTIVE_CELLS_FILE = ESP32_DIR / "active_cells.json"   # ONLY main.py writes this file (atomic)
TELEMETRY_FILE = ESP32_DIR / "drone_telemetry.json"
ESP32_ALERTS_FILE = ESP32_DIR / "alerts.json"
LOCAL_MISSIONS_FILE = DATA_DIR / "local" / "drone_missions.json"
SEED_MARKER_FILE = DATA_DIR / "local" / ".seeded_demo_sos"
_ESRI_BACKOFF_UNTIL: float = 0.0
for _ext, _mt in ((".js", "text/javascript"), (".mjs", "text/javascript"), (".json", "application/json"),
                  (".woff2", "font/woff2"), (".geojson", "application/geo+json")):
    mimetypes.add_type(_mt, _ext)


def _make_fallback_jpeg() -> bytes:
    """Create a 256x256 warm sandy-steppe JPEG fallback tile in memory."""
    buf = io.BytesIO()
    Image.new("RGB", (256, 256), (203, 189, 163)).save(buf, format="JPEG", quality=80)
    return buf.getvalue()


_FALLBACK_TILE_BYTES = _make_fallback_jpeg()


def _upscale_ancestor_tile(z: int, x: int, y: int) -> Optional[bytes]:
    """Crop and bilinear-upscale the nearest cached ancestor tile for offline high-zoom continuity."""
    max_dz = max(0, z - 6)
    for dz in range(1, max_dz + 1):
        z_anc = z - dz
        x_anc = x >> dz
        y_anc = y >> dz
        for root in (LOCAL_TILES, TILES):
            anc = root / str(z_anc) / str(x_anc) / f"{y_anc}.jpg"
            if anc.exists():
                try:
                    with Image.open(anc) as raw:
                        im = raw.convert("RGB")
                        w, h = im.size
                        scale = 1 << dz
                        ix = x & (scale - 1)
                        iy = y & (scale - 1)
                        box = (
                            ix * w / scale,
                            iy * h / scale,
                            (ix + 1) * w / scale,
                            (iy + 1) * h / scale,
                        )
                        out = im.transform(
                            (256, 256),
                            Image.Transform.EXTENT,
                            box,
                            resample=Image.Resampling.BILINEAR,
                        )
                        buf = io.BytesIO()
                        out.save(buf, format="JPEG", quality=85)
                        return buf.getvalue()
                except Exception:
                    continue
    return None

GRAPH = Graph.load(DATA_DIR / "geo" / "roads.geojson")
KB = KnowledgeBase.load()
MITS = Mitigations.load()
ASSISTANT = Assistant(GRAPH, KB)
CALC_REGISTRY: Dict[str, Any] = {}
threading.Thread(target=lambda: get_local_slm().load(), daemon=True).start()

SYNC_INTERVAL_S = 30
_SYNC_STOP = threading.Event()
_SYNC_THREAD: Optional[threading.Thread] = None


@contextlib.asynccontextmanager
async def _lifespan(_app: FastAPI):
    _start_sync_thread()
    try:
        yield
    finally:
        _SYNC_STOP.set()


app = FastAPI(title="SafeTrip Mangystau", lifespan=_lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")
# 3D viewer (filled by another task; may be empty or missing). Same origin/port as the app: relative links work.
_3D_DIR = STATIC / "3d"
if os.environ.get("SAFETRIP_3D", "1") != "0" and _3D_DIR.is_dir():
    app.mount("/3d", StaticFiles(directory=str(_3D_DIR), html=True), name="3d")


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@app.middleware("http")
async def _guard(request: Request, call_next):
    """One place for the shift-token check + rate limits on the open critical paths.

    Endpoint functions are plain functions (tests call them directly) - they never see this middleware.
    """
    method, path = request.method, request.url.path
    ip = _client_ip(request)
    if method == "POST" and path.rstrip("/") == "/api/sos/send":
        if not auth.RATE.hit("sos:" + ip, auth.SOS_PER_MIN):
            return JSONResponse({"ok": False, "error": "rate_limited"}, status_code=429, headers={"Retry-After": "60"})
    elif method == "POST" and path.rstrip("/") == "/api/incidents":
        if not auth.RATE.hit("inc:" + ip, auth.INCIDENT_POST_PER_MIN):
            return JSONResponse({"ok": False, "error": "rate_limited"}, status_code=429, headers={"Retry-After": "60"})
    if auth.auth_enabled() and auth.is_protected(method, path):
        if auth.verify_token(request.headers.get(auth.TOKEN_HEADER)) is None:
            return JSONResponse({"ok": False, "error": "auth_required"}, status_code=401)
    return await call_next(request)


class TripForm(BaseModel):
    nodes: List[str]
    start_at: str
    drive: str = "4WD"
    full_range_km: float = 450
    fuel_pct: float = 80
    vehicles: int = 1
    people: int = 2
    water_l: float = 15
    days: int = 1
    temp_c: float = 22
    gust_m_s: float = 7
    rain_72h_mm: float = 0
    cliff_dist_m: Optional[float] = None


class AskForm(BaseModel):
    lang: str = "ru"
    question: str
    node: Optional[str] = None
    target: Optional[str] = None
    now: Optional[str] = None
    use_slm: bool = True


class SosForm(BaseModel):
    # /api/sos/send is open (critical path), so every field is bounded.
    lat: Optional[float] = Field(None, ge=-90, le=90)
    lon: Optional[float] = Field(None, ge=-180, le=180)
    people: int = Field(2, ge=0, le=500)
    vehicle: str = Field("4WD", max_length=80)
    water_l: float = Field(8, ge=0, le=100000)
    incident: str = Field("", max_length=500)
    return_deadline: Optional[str] = Field(None, max_length=40)
    uid: Optional[str] = Field(None, max_length=64)            # client-generated incident uid (idempotency key)
    incident_uid: Optional[str] = Field(None, max_length=64)   # alias; either one is accepted


@app.get("/tiles/{z}/{x}/{y}.jpg")
def tile(z: int, x: int, y: int) -> Response:
    """Serve pre-cached, on-demand fetched, or ancestor-upscaled satellite tiles (never 204)."""
    global _ESRI_BACKOFF_UNTIL
    hdr_cached = {"Cache-Control": "public, max-age=86400"}
    for root in (TILES, LOCAL_TILES):
        p = root / str(z) / str(x) / f"{y}.jpg"
        if p.exists():
            return FileResponse(p, media_type="image/jpeg", headers=hdr_cached)

    if os.environ.get("SAFETRIP_OFFLINE") != "1" and time.monotonic() >= _ESRI_BACKOFF_UNTIL and 6 <= z <= 17:
        url = f"https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
        try:
            r = requests.get(url, timeout=2.5, headers={"User-Agent": "SafeTripMangystau/1.0"})
            if r.status_code == 200 and len(r.content) >= 400 and "image" in r.headers.get("Content-Type", ""):
                dest = LOCAL_TILES / str(z) / str(x) / f"{y}.jpg"
                dest.parent.mkdir(parents=True, exist_ok=True)
                tmp = dest.with_name(f"{y}.{os.getpid()}.{threading.get_ident()}.tmp")
                tmp.write_bytes(r.content)
                os.replace(tmp, dest)
                return Response(content=r.content, media_type="image/jpeg", headers=hdr_cached)
        except requests.RequestException:
            _ESRI_BACKOFF_UNTIL = time.monotonic() + 20.0
        except Exception:
            pass

    upscaled = _upscale_ancestor_tile(z, x, y)
    if upscaled is not None:
        return Response(content=upscaled, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    return Response(content=_FALLBACK_TILE_BYTES, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/meta")
def api_meta() -> Dict[str, Any]:
    places = []
    for p in KB.places:
        lon, lat = p["coordinates"]
        places.append({
            "id": p["id"], "type": p["type"], "lat": lat, "lon": lon,
            "fuel": bool((p.get("services") or {}).get("fuel")),
            "services": p.get("services") or {},
            "names": {lg: (p["names"].get(lg) or p["names"]["ru"])[0] for lg in ("ru", "kk", "en")},
            "fields": {fn: {lg: v[lg]["text"] for lg in v} for fn, v in p["fields"].items()},
            "source": p.get("source"), "source_date": p.get("source_date"), "verified": p.get("verified", False),
        })
    seen, edges = set(), []
    for e in GRAPH.edges:
        key = tuple(sorted((e["from"], e["to"])))
        if key in seen:
            continue
        seen.add(key)
        edges.append({"id": e["id"], "from": e["from"], "to": e["to"], "km": e["km"], "surface": e["surface"],
                      "no_coverage": e["no_coverage"], "offroad": e["offroad"], "sor": e["sor"],
                      "path": e.get("path", [])})
    return {"date": "2026-11-30", "places": places, "edges": edges, "disclaimer": DISCLAIMER,
            "demo": auth.is_demo()}


@app.post("/api/assess")
def api_assess(f: TripForm) -> Dict[str, Any]:
    start = datetime.fromisoformat(f.start_at)
    if start.tzinfo is None:
        start = start.replace(tzinfo=TZ_LOCAL)
    days: List[Dict[str, Any]] = []
    for d in range(max(1, f.days)):
        nodes = f.nodes if d == 0 else [f.nodes[-1]]
        day = {"day": d + 1, "nodes": nodes, "start_at": (start + timedelta(days=d)).isoformat(), "stops": []}
        if d == 0 and f.cliff_dist_m is not None:
            day["camps"] = [{"id": "camp", "node": f.nodes[-1], "cliff_dist_m": f.cliff_dist_m}]
        days.append(day)
    trip = {
        "trip_id": "APP-" + start.strftime("%Y%m%d%H%M"),
        "days": days,
        "vehicle": {"drive": f.drive, "full_range_km": f.full_range_km, "fuel_fraction": f.fuel_pct / 100.0},
        "vehicles": f.vehicles, "people": f.people, "water_l": f.water_l,
        "weather": {"temp_c": f.temp_c, "gust_m_s": f.gust_m_s, "rain_72h_mm": f.rain_72h_mm},
        "fuel_available": KB.fuel_stations(),
    }
    res = assess_trip(trip, GRAPH, KB, MITS)
    res["trip"] = {"nodes": f.nodes, "start_at": start.isoformat(timespec="minutes"), "people": f.people,
                   "vehicles": f.vehicles}
    return res


def _ask_context(question: str, node: Optional[str], target: Optional[str]) -> Dict[str, Any]:
    """The «Я здесь» / «Цель» selectors always hold a value, so places named in the question win over them:
    «ближайшая больница от Тузбаира» is counted from Tuzbair, not from the selector's Aktau.
    The selector start is kept only for a route or sunset to ONE named place («как доехать до Бозжыры»)."""
    ctx: Dict[str, Any] = {"trip_id": "APP"}
    named = KB.find_places(question)
    if node:
        ctx["node"] = node
    if target:
        ctx["target"] = target
    if named:
        ctx.pop("target", None)
        intents = _classify_all(question)
        keeps_start = len(named) == 1 and bool(intents) and intents[0] in ("route_info", "sunset") \
            and named[0] != ctx.get("node")
        if not keeps_start:
            ctx.pop("node", None)
        elif intents[0] == "sunset":
            ctx["target"] = named[0]
    return ctx


@app.post("/api/ask")
def api_ask(f: AskForm) -> Dict[str, Any]:
    ctx = _ask_context(f.question, f.node, f.target)
    if f.now:
        ctx["now"] = f.now if "+" in f.now[10:] else f.now + "+05:00"
    res = ASSISTANT.ask({"qid": "app", "lang": f.lang, "question": f.question, "context": ctx}, use_slm=f.use_slm)
    CALC_REGISTRY.update(res.get("calc") or {})
    return res


@app.get("/api/slm/status")
def api_slm_status() -> Dict[str, Any]:
    st = dict(get_local_slm().status())
    # Cloud demo (Render, 512 MB) cannot hold the 308 MB model; say so instead of looking like there is no local AI.
    st["hosted_demo"] = os.environ.get("SAFETRIP_HOSTED_DEMO") == "1"
    return st


@app.get("/api/source")
def api_source(ref: str, lang: str = "ru") -> Any:
    src = resolve_source(ref, KB, lang, CALC_REGISTRY)
    if not src:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return src


@app.post("/api/sos")
def api_sos(f: SosForm) -> Dict[str, Any]:
    return make_sos(f.lat, f.lon, f.people, f.vehicle, f.water_l, f.incident or "Need help", f.return_deadline)


@app.get("/api/weather")
def api_weather(lat: float, lon: float) -> Any:
    """Live weather hint for the trip form (Open-Meteo, cached 30 min).  Open, no auth.

    Only Mangystau-ish coordinates (lat 40..47, lon 49..57) -> otherwise 400.  Offline / any failure ->
    200 with {"ok": false, "reason": ...}: the form then asks for manual input.
    """
    if not (40.0 <= lat <= 47.0 and 49.0 <= lon <= 57.0):
        return JSONResponse({"ok": False, "reason": "out_of_range"}, status_code=400)
    return fetch_weather(lat, lon)


@app.get("/api/locate")
def api_locate() -> Dict[str, Any]:
    """Never pretend to know where the *user* is.

    The server cannot see the phone's GPS.  We only offer a coarse IP-based hint (the IP is the server's,
    not necessarily the user's), always with ok=false + approximate=true so the UI must warn and ask for
    manual coordinates.  No more silent "Aktau" fallback.
    """
    out: Dict[str, Any] = {"ok": False, "error": "no_browser_geo", "hint": "введите координаты вручную",
                           "approximate": False}
    if os.environ.get("SAFETRIP_OFFLINE") == "1":
        return out
    try:
        r = requests.get("http://ip-api.com/json/?fields=status,lat,lon,city", timeout=2.5)
        if r.status_code == 200:
            data = r.json()
            if data.get("status") == "success":
                lat, lon = float(data["lat"]), float(data["lon"])
                if 41.0 <= lat <= 46.5 and 49.5 <= lon <= 56.5:
                    out.update({"approximate": True, "lat": round(lat, 5), "lon": round(lon, 5),
                                "source": str(data.get("city") or "ip")})
    except Exception:
        pass
    return out


def _replace_with_retry(tmp: Path, path: Path, retries: int = 5) -> None:
    last: Optional[Exception] = None
    for i in range(retries):
        try:
            os.replace(tmp, path)
            return
        except PermissionError as exc:  # Windows: reader holds the file open
            last = exc
            time.sleep(0.05 * (i + 1))
    with contextlib.suppress(OSError):
        tmp.unlink()
    raise last  # type: ignore[misc]


def _write_json_atomic(path: Path, payload: Any, retries: int = 5) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    _replace_with_retry(tmp, path, retries=retries)


def _get_db_url() -> str:
    if os.environ.get("SAFETRIP_OFFLINE") == "1":
        return ""
    db_url = os.getenv("DATABASE_URL", "").strip()
    if not db_url:
        for env_file in (BASE.parent / ".env.local", BASE.parent / ".env", ESP32_DIR / ".env"):
            if env_file.exists():
                for line in env_file.read_text(encoding="utf-8").splitlines():
                    if line.startswith("DATABASE_URL="):
                        db_url = line.split("=", 1)[1].strip().strip('"').strip("'")
                        break
            if db_url:
                break
    return db_url


_SCHEMA_OK = False
_SCHEMA_LOCK = threading.Lock()


def _ensure_rescue_tables(conn: Any) -> None:
    """Create/upgrade tables. Additive only (IF NOT EXISTS); runs once per process, not on every poll."""
    global _SCHEMA_OK
    if _SCHEMA_OK:
        return
    with _SCHEMA_LOCK:
        if _SCHEMA_OK:
            return
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS sos_alerts (
                    id BIGSERIAL PRIMARY KEY,
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    lat DOUBLE PRECISION,
                    lon DOUBLE PRECISION,
                    maps_url TEXT,
                    people INTEGER,
                    vehicle TEXT,
                    water_l DOUBLE PRECISION,
                    return_deadline TEXT,
                    incident TEXT,
                    sms_text TEXT,
                    status TEXT DEFAULT 'new',
                    search_query TEXT,
                    assigned_rescuer TEXT
                );
                ALTER TABLE sos_alerts ADD COLUMN IF NOT EXISTS status TEXT DEFAULT 'new';
                ALTER TABLE sos_alerts ADD COLUMN IF NOT EXISTS search_query TEXT;
                ALTER TABLE sos_alerts ADD COLUMN IF NOT EXISTS assigned_rescuer TEXT;

                CREATE TABLE IF NOT EXISTS drone_missions (
                    id BIGSERIAL PRIMARY KEY,
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    updated_at TIMESTAMPTZ DEFAULT NOW(),
                    sos_id BIGINT,
                    rescuer TEXT,
                    description TEXT NOT NULL,
                    target_lat DOUBLE PRECISION,
                    target_lon DOUBLE PRECISION,
                    status TEXT DEFAULT 'searching',
                    match_id BIGINT
                );

                CREATE TABLE IF NOT EXISTS person_matches (
                    id BIGSERIAL PRIMARY KEY,
                    detected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    description TEXT NOT NULL,
                    confidence INTEGER NOT NULL,
                    reason TEXT,
                    provider TEXT,
                    lat DOUBLE PRECISION NOT NULL,
                    lon DOUBLE PRECISION NOT NULL,
                    maps_url TEXT NOT NULL,
                    bbox_x1 INTEGER,
                    bbox_y1 INTEGER,
                    bbox_x2 INTEGER,
                    bbox_y2 INTEGER,
                    photo_path TEXT,
                    photo_mime TEXT NOT NULL DEFAULT 'image/jpeg',
                    photo_base64 TEXT
                );

                -- incident hub (additive): string uid is the key shared by SOS, mission and matches
                ALTER TABLE sos_alerts ADD COLUMN IF NOT EXISTS uid TEXT;
                ALTER TABLE sos_alerts ADD COLUMN IF NOT EXISTS incident_uid TEXT;
                CREATE UNIQUE INDEX IF NOT EXISTS sos_alerts_uid_ux ON sos_alerts(uid) WHERE uid IS NOT NULL;
                ALTER TABLE drone_missions ADD COLUMN IF NOT EXISTS incident_uid TEXT;
                ALTER TABLE person_matches ADD COLUMN IF NOT EXISTS incident_uid TEXT;
                ALTER TABLE person_matches ADD COLUMN IF NOT EXISTS cell_id TEXT;
                ALTER TABLE person_matches ADD COLUMN IF NOT EXISTS loc_kind TEXT;
                """
                + INCIDENTS_DDL
            )
        conn.commit()
        _SCHEMA_OK = True


_NEON_DOWN_UNTIL = 0.0
NEON_BACKOFF_S = 25.0


def _neon_connect(timeout: int = 5, force: bool = False) -> Any:
    """psycopg2 connection with a timeout and a short back-off after a failure, so a dead Neon costs the
    4-second polling of the dashboard one wait per ~25 s instead of one per request. Raises on failure."""
    global _NEON_DOWN_UNTIL
    db_url = _get_db_url()
    if not db_url:
        raise RuntimeError("no_db")
    if not force and time.monotonic() < _NEON_DOWN_UNTIL:
        raise RuntimeError("neon_backoff")
    try:
        import psycopg2  # optional dependency (online only)

        conn = psycopg2.connect(db_url, connect_timeout=timeout)
        try:
            _ensure_rescue_tables(conn)
        except Exception:
            conn.close()
            raise
    except Exception:
        _NEON_DOWN_UNTIL = time.monotonic() + NEON_BACKOFF_S
        raise
    _NEON_DOWN_UNTIL = 0.0
    return conn


INCIDENTS = IncidentStore(DATA_DIR / "local" / "incidents.json", cloud=NeonIncidents(lambda: _neon_connect(5)))


def _sync_sos_neon(rec: Dict[str, Any]) -> Optional[int]:
    """Insert one SOS into Neon (idempotent by uid). Returns the Neon id or None."""
    db_url = _get_db_url()
    if not db_url:
        return None
    try:
        import psycopg2  # optional sync when online
        conn = psycopg2.connect(db_url, connect_timeout=3)
        try:
            _ensure_rescue_tables(conn)
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO sos_alerts (lat, lon, maps_url, people, vehicle, water_l, return_deadline, incident, sms_text, status, search_query, assigned_rescuer, uid, incident_uid)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (uid) WHERE uid IS NOT NULL DO NOTHING
                    RETURNING id;
                    """,
                    (
                        rec["lat"], rec["lon"], rec["maps_url"], rec["people"],
                        rec["vehicle"], rec["water_l"], rec.get("return_deadline"),
                        rec["incident"], rec["text"],
                        rec.get("status", "new"), rec.get("search_query"), rec.get("assigned_rescuer"),
                        rec.get("uid"), rec.get("incident_uid"),
                    ),
                )
                row = cur.fetchone()
                if row is None and rec.get("uid"):
                    cur.execute("SELECT id FROM sos_alerts WHERE uid = %s;", (rec["uid"],))
                    row = cur.fetchone()
            conn.commit()
            return int(row[0]) if row else None
        finally:
            conn.close()
    except Exception:
        return None


_SOS_LOCK = threading.RLock()   # read-modify-write of sos_dispatches.jsonl (request threads + sync thread)


def _sos_file() -> Path:
    return DATA_DIR / "local" / "sos_dispatches.jsonl"


def _read_local_sos() -> List[Dict[str, Any]]:
    dispatch_file = _sos_file()
    if not dispatch_file.exists():
        return []
    out: List[Dict[str, Any]] = []
    for line in dispatch_file.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    return out


def _write_local_sos(rows: List[Dict[str, Any]]) -> None:
    dispatch_file = _sos_file()
    dispatch_file.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + ("\n" if rows else "")
    tmp = dispatch_file.with_name(f"{dispatch_file.stem}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    _replace_with_retry(tmp, dispatch_file)


def _normalize_sos_row(r: Dict[str, Any]) -> Dict[str, Any]:
    lat = r.get("lat")
    lon = r.get("lon")
    has_coords = lat is not None and lon is not None
    lat_f = float(lat) if has_coords else None
    lon_f = float(lon) if has_coords else None
    created_at = r.get("created_at")
    if hasattr(created_at, "isoformat"):
        created_at = created_at.isoformat()
    sid = r.get("id") or r.get("dispatch_id")
    return {
        "id": int(sid) if sid is not None else 0,
        "uid": r.get("uid") or r.get("incident_uid"),
        "incident_uid": r.get("incident_uid") or r.get("uid"),
        "created_at": created_at or "",
        "lat": lat_f,
        "lon": lon_f,
        "maps_url": r.get("maps_url") or (f"https://maps.google.com/?q={lat_f:.5f},{lon_f:.5f}" if has_coords else ""),
        "loc_kind": r.get("loc_kind") or ("exact" if has_coords else "unknown"),
        "location_is_estimate": bool(r.get("location_is_estimate", not has_coords)),
        "people": int(r.get("people") or 1),
        "vehicle": str(r.get("vehicle") or "4WD"),
        "water_l": float(r.get("water_l") or 0),
        "return_deadline": r.get("return_deadline"),
        "incident": str(r.get("incident") or "Need help"),
        "sms_text": str(r.get("sms_text") or r.get("text") or ""),
        "status": str(r.get("status") or "new"),
        "search_query": r.get("search_query"),
        "assigned_rescuer": r.get("assigned_rescuer"),
        "drill": bool(r.get("drill")),
    }


# SOS statuses use the frontend vocabulary (new / searching / resolved); rank decides the winner on merge.
_SOS_RANK = {"new": 0, "assigned": 1, "accepted": 1, "searching": 2, "found": 3, "resolved": 4, "closed": 4}
_SOS_TO_INCIDENT = {"resolved": "closed", "closed": "closed", "found": "found", "searching": "searching",
                    "assigned": "assigned", "accepted": "assigned"}


def _ts_key(s: Any) -> float:
    try:
        d = datetime.fromisoformat(str(s))
        if d.tzinfo is None:
            d = d.replace(tzinfo=TZ_LOCAL)
        return d.timestamp()
    except Exception:
        return 0.0


def _merge_sos(neon_rows: List[Dict[str, Any]], local_rows: List[Dict[str, Any]], limit: int = 100) -> List[Dict[str, Any]]:
    """Union of Neon and local SOS rows (both already normalized), one row per uid.

    Rows without a uid (legacy) are matched by numeric id.  On a duplicate the Neon row wins (its id is the
    canonical one) but the furthest status of the two is kept, so a status set while Neon was down survives.
    """
    merged: Dict[str, Dict[str, Any]] = {}
    for r in neon_rows:
        merged[r["uid"] or f"id:{r['id']}"] = dict(r)
    for r in local_rows:
        key = r["uid"] or f"id:{r['id']}"
        cur = merged.get(key)
        if cur is None:
            merged[key] = dict(r)
        elif _SOS_RANK.get(r["status"], 0) > _SOS_RANK.get(cur["status"], 0):
            cur["status"] = r["status"]
            for f in ("assigned_rescuer", "search_query"):
                if r.get(f) is not None:
                    cur[f] = r[f]
    out = sorted(merged.values(), key=lambda r: (_ts_key(r["created_at"]), r["id"]), reverse=True)
    return out[:limit]


def _fetch_neon_sos() -> List[Dict[str, Any]]:
    """Neon rows (normalized). Raises if Neon is unavailable - the caller falls back to the local file."""
    import psycopg2.extras

    conn = _neon_connect(3)
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("SELECT * FROM sos_alerts ORDER BY id DESC LIMIT 100;")
            return [_normalize_sos_row(dict(r)) for r in cur.fetchall()]
    finally:
        conn.close()


def _sos_matches(r: Dict[str, Any], sos_id: Optional[int], uid: Optional[str]) -> bool:
    """uid wins when given; the numeric id is only a legacy fallback."""
    if uid:
        return r.get("uid") == uid or r.get("incident_uid") == uid
    return sos_id is not None and int(r.get("id") or r.get("dispatch_id") or 0) == sos_id


def _sync_sos_pending() -> int:
    """Push local SOS rows Neon has not seen (synced == False) and status edits made while it was down."""
    done = 0
    with _SOS_LOCK:
        rows = _read_local_sos()
        todo = [r for r in rows if r.get("synced") is False and r.get("uid")]
        dirty = [r for r in rows if r.get("status_dirty") and r.get("uid") and r.get("synced") is not False]
    for r in todo:
        nid = _sync_sos_neon(r)
        if nid is None:
            break
        done += 1
        with _SOS_LOCK:
            cur_rows = _read_local_sos()
            for c in cur_rows:
                if c.get("uid") == r["uid"]:
                    c["synced"] = True
                    c["neon_id"] = nid
            _write_local_sos(cur_rows)
    for r in dirty:
        try:
            conn = _neon_connect(3, force=True)
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE sos_alerts SET status = %s, assigned_rescuer = COALESCE(%s, assigned_rescuer),"
                        " search_query = COALESCE(%s, search_query) WHERE uid = %s;",
                        (r.get("status"), r.get("assigned_rescuer"), r.get("search_query"), r["uid"]),
                    )
                conn.commit()
            finally:
                conn.close()
        except Exception:
            break
        done += 1
        with _SOS_LOCK:
            cur_rows = _read_local_sos()
            for c in cur_rows:
                if c.get("uid") == r["uid"]:
                    c.pop("status_dirty", None)
            _write_local_sos(cur_rows)
    return done


def _sync_pass() -> Dict[str, int]:
    """One background pass: if Neon answers (5 s timeout), push everything local that is not synced yet."""
    if not _get_db_url():
        return {"incidents": 0, "sos": 0}
    try:
        _neon_connect(5, force=True).close()
    except Exception:
        return {"incidents": 0, "sos": 0}
    return {"incidents": INCIDENTS.sync_pending(), "sos": _sync_sos_pending()}


def _sync_loop() -> None:
    while not _SYNC_STOP.is_set():
        try:
            _sync_pass()
        except Exception:
            pass
        if _SYNC_STOP.wait(SYNC_INTERVAL_S):
            break


def _start_sync_thread() -> None:
    """At startup and then every 30 s, in a daemon thread. SAFETRIP_SYNC=0 disables it."""
    global _SYNC_THREAD
    if os.environ.get("SAFETRIP_SYNC", "1") == "0":
        return
    if _SYNC_THREAD is not None and _SYNC_THREAD.is_alive():
        return
    _SYNC_STOP.clear()
    _SYNC_THREAD = threading.Thread(target=_sync_loop, name="safetrip-sync", daemon=True)
    _SYNC_THREAD.start()


def _seed_initial_sos_if_needed() -> None:
    if SEED_MARKER_FILE.exists() or os.environ.get("SAFETRIP_NO_SEED") == "1":
        return
    try:
        local_rows = _read_local_sos()
        neon_count = 0
        db_url = _get_db_url()
        if db_url:
            try:
                import psycopg2
                conn = psycopg2.connect(db_url, connect_timeout=3)
                try:
                    _ensure_rescue_tables(conn)
                    with conn.cursor() as cur:
                        cur.execute("SELECT COUNT(*) FROM sos_alerts;")
                        neon_count = int(cur.fetchone()[0])
                finally:
                    conn.close()
            except Exception:
                pass
        if len(local_rows) == 0 and neon_count == 0:
            now_iso = datetime.now(TZ_LOCAL).isoformat(timespec="seconds")
            demos = [
                {
                    "lat": 43.41500, "lon": 54.07000, "people": 2, "vehicle": "Toyota Prado 4WD",
                    "water_l": 4.0, "return_deadline": "2026-11-30T18:00:00",
                    "incident": "Застряли у солончака Бозжыры, водитель в черной футболке вышел на склон искать связь",
                },
                {
                    "lat": 44.05830, "lon": 53.19170, "people": 3, "vehicle": "Mitsubishi Pajero 4WD",
                    "water_l": 5.0, "return_deadline": "2026-11-30T17:30:00",
                    "incident": "Увязли в мокром соре Тузбаир после дождя, нужна эвакуация",
                },
            ]
            new_local = []
            for idx, d in enumerate(demos, start=1):
                sos_res = make_sos(d["lat"], d["lon"], d["people"], d["vehicle"], d["water_l"], d["incident"], d["return_deadline"])
                rec = {
                    "dispatch_id": idx,
                    "id": idx,
                    "uid": f"inc_demo_{idx:04d}",
                    "incident_uid": f"inc_demo_{idx:04d}",
                    "drill": True,   # fictional demo data, flagged as such
                    "created_at": now_iso,
                    "lat": d["lat"],
                    "lon": d["lon"],
                    "maps_url": f"https://maps.google.com/?q={d['lat']:.5f},{d['lon']:.5f}",
                    "people": d["people"],
                    "vehicle": d["vehicle"],
                    "water_l": d["water_l"],
                    "return_deadline": d["return_deadline"],
                    "incident": d["incident"],
                    "text": sos_res.get("text", ""),
                    "status": "new",
                    "search_query": None,
                    "assigned_rescuer": None,
                }
                neon_id = _sync_sos_neon(rec)
                if neon_id is not None:
                    rec["id"] = neon_id
                    rec["dispatch_id"] = neon_id
                rec["synced"] = neon_id is not None
                new_local.append(rec)
                try:
                    INCIDENTS.create(rec["uid"], "drill", lat=d["lat"], lon=d["lon"], people=d["people"],
                                     vehicle=d["vehicle"], note=d["incident"][:500], sos_id=rec["id"])
                except Exception:
                    pass
            with _SOS_LOCK:
                _write_local_sos(new_local)
        SEED_MARKER_FILE.parent.mkdir(parents=True, exist_ok=True)
        SEED_MARKER_FILE.write_text(datetime.now(TZ_LOCAL).isoformat(timespec="seconds"), encoding="utf-8")
    except Exception:
        pass


class LoginForm(BaseModel):
    role: str = Field(max_length=20)
    name: str = Field("", max_length=80)
    code: str = Field("", max_length=64)


class SosPatchForm(BaseModel):
    status: str = Field(max_length=20)
    assigned_rescuer: Optional[str] = Field(None, max_length=120)
    search_query: Optional[str] = Field(None, max_length=500)
    uid: Optional[str] = Field(None, max_length=64)   # preferred over the numeric id in the URL


class DroneMissionForm(BaseModel):
    description: str
    sos_id: Optional[int] = None
    incident_uid: Optional[str] = Field(None, max_length=64)
    target_lat: Optional[float] = None
    target_lon: Optional[float] = None
    rescuer: str = "ДЧС-112"


class IncidentForm(BaseModel):
    uid: Optional[str] = Field(None, max_length=64)
    kind: str = Field("lost", max_length=10)
    lat: Optional[float] = Field(None, ge=-90, le=90)
    lon: Optional[float] = Field(None, ge=-180, le=180)
    people: Optional[int] = Field(None, ge=0, le=500)
    vehicle: Optional[str] = Field(None, max_length=80)
    note: Optional[str] = Field(None, max_length=500)
    sos_id: Optional[int] = None
    mission_id: Optional[int] = None
    best_match_id: Optional[int] = None
    zone: Optional[Dict[str, Any]] = None


class IncidentPatchForm(BaseModel):
    status: str = Field(max_length=20)


class CellMarkForm(BaseModel):
    cell_id: str = Field(max_length=8)
    state: str = Field(max_length=10)
    incident_uid: Optional[str] = Field(None, max_length=64)


@app.post("/api/auth/login")
def api_auth_login(f: LoginForm, request: Request = None) -> Dict[str, Any]:  # type: ignore[assignment]
    role = f.role.strip().lower()
    if role not in ("tourist", "rescuer"):
        return {"ok": False, "error": "invalid_role"}
    if role == "rescuer":
        ip = _client_ip(request) if request is not None else None
        if ip is not None and auth.RATE.count("login:" + ip) >= auth.LOGIN_FAILS_PER_MIN:
            return {"ok": False, "error": "too_many_attempts"}
        if not auth.check_code(f.code):
            if ip is not None:
                auth.RATE.add("login:" + ip)
            return {"ok": False, "error": "invalid_code"}
    default_name = "Спасатель ДЧС-112" if role == "rescuer" else "Турист"
    name = f.name.strip() or default_name
    if role == "rescuer":
        token, exp = auth.issue_token(name)
        return {"ok": True, "role": role, "name": name, "token": token, "exp": exp}
    return {"ok": True, "role": role, "name": name}


def _sos_send_response(sos_res: Dict[str, Any], rec: Dict[str, Any], neon_saved: bool, duplicate: bool = False) -> Dict[str, Any]:
    out = {
        **sos_res,
        "sent": True,
        "dispatch_id": rec["dispatch_id"],
        "uid": rec.get("uid"),
        "incident_uid": rec.get("incident_uid"),
        "neon_saved": neon_saved,
        "maps_url": rec["maps_url"],
        "created_at": rec["created_at"],
    }
    if duplicate:
        out["duplicate"] = True
    return out


@app.post("/api/sos/send")
def api_sos_send(f: SosForm) -> Dict[str, Any]:
    sos_res = make_sos(f.lat, f.lon, f.people, f.vehicle, f.water_l, f.incident or "Need help", f.return_deadline)
    if not sos_res.get("ready"):
        return sos_res
    lat, lon = float(f.lat), float(f.lon)  # type: ignore[arg-type]
    maps_url = f"https://maps.google.com/?q={lat:.5f},{lon:.5f}"
    created_at = datetime.now(TZ_LOCAL).isoformat(timespec="seconds")
    uid = f.uid or f.incident_uid
    if not valid_uid(uid):
        uid = new_uid()
    with _SOS_LOCK:
        existing = _read_local_sos()
        dup = next((r for r in existing if r.get("uid") == uid or r.get("incident_uid") == uid), None)
        if dup is not None:   # same uid again (client retry / outbox replay): no second record
            return _sos_send_response(sos_res, dup, bool(dup.get("neon_id") or dup.get("synced")), duplicate=True)
        next_id = max([int(x.get("id") or x.get("dispatch_id") or 0) for x in existing] + [0]) + 1
        record = {
            "dispatch_id": next_id,
            "id": next_id,
            "uid": uid,
            "incident_uid": uid,
            "created_at": created_at,
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "maps_url": maps_url,
            "people": f.people,
            "vehicle": f.vehicle,
            "water_l": f.water_l,
            "return_deadline": f.return_deadline,
            "incident": f.incident or "Need help",
            "text": sos_res["text"],
            "status": "new",
            "search_query": None,
            "assigned_rescuer": None,
            "synced": False,
        }
        # Local copy first: the SOS must survive even if Neon hangs for its 3 s timeout.
        existing.append(record)
        _write_local_sos(existing)
    neon_id = _sync_sos_neon(record)
    neon_saved = neon_id is not None
    if neon_saved:
        with _SOS_LOCK:
            rows = _read_local_sos()
            for r in rows:
                if r.get("uid") == uid:
                    r["synced"] = True
                    r["neon_id"] = neon_id
                    r["id"] = neon_id
                    r["dispatch_id"] = neon_id
            _write_local_sos(rows)
        record["id"] = record["dispatch_id"] = neon_id
    try:
        INCIDENTS.create(uid, "sos", lat=round(lat, 5), lon=round(lon, 5), people=f.people, vehicle=f.vehicle,
                         note=(f.incident or "Need help")[:500], sos_id=record["dispatch_id"])
        INCIDENTS.update(uid, sos_id=record["dispatch_id"])
    except Exception:
        pass
    return _sos_send_response(sos_res, record, neon_saved)


@app.get("/api/rescue/sos")
def api_rescue_sos() -> Dict[str, Any]:
    _seed_initial_sos_if_needed()
    try:
        neon_rows = _fetch_neon_sos() if _get_db_url() else []
    except Exception:
        neon_rows = []
    with _SOS_LOCK:
        local_rows = [_normalize_sos_row(r) for r in _read_local_sos()]
    # MERGE (not "Neon, else local"): an SOS created while Neon was down must not vanish when it comes back.
    return {"ok": True, "alerts": _merge_sos(neon_rows, local_rows)}


@app.patch("/api/rescue/sos/{sos_id}")
def api_rescue_sos_patch(sos_id: int, f: SosPatchForm) -> Dict[str, Any]:
    uid = f.uid if valid_uid(f.uid) else None
    neon_ok = False
    db_url = _get_db_url()
    if db_url:
        try:
            import psycopg2
            conn = psycopg2.connect(db_url, connect_timeout=3)
            try:
                _ensure_rescue_tables(conn)
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE sos_alerts
                        SET status = %s,
                            assigned_rescuer = COALESCE(%s, assigned_rescuer),
                            search_query = COALESCE(%s, search_query)
                        WHERE """ + ("uid = %s;" if uid else "id = %s;"),
                        (f.status, f.assigned_rescuer, f.search_query, uid or sos_id),
                    )
                conn.commit()
                neon_ok = True
            finally:
                conn.close()
        except Exception:
            pass
    inc_uid = uid
    with _SOS_LOCK:
        local_rows = _read_local_sos()
        changed = False
        for r in local_rows:
            if _sos_matches(r, sos_id, uid):
                r["status"] = f.status
                if f.assigned_rescuer is not None:
                    r["assigned_rescuer"] = f.assigned_rescuer
                if f.search_query is not None:
                    r["search_query"] = f.search_query
                if not neon_ok:
                    r["status_dirty"] = True    # background sync pushes it when Neon is back
                inc_uid = inc_uid or r.get("incident_uid") or r.get("uid")
                changed = True
        if changed:
            _write_local_sos(local_rows)
    mapped = _SOS_TO_INCIDENT.get(f.status)
    if inc_uid and mapped:
        try:
            INCIDENTS.update(inc_uid, status=mapped)
        except Exception:
            pass
        if mapped == "closed":
            _stop_mission_of_incident(inc_uid)
    return {"ok": True}


_MISSIONS_LOCK = threading.RLock()


def _read_local_missions() -> List[Dict[str, Any]]:
    if not LOCAL_MISSIONS_FILE.exists():
        return []
    try:
        data = json.loads(LOCAL_MISSIONS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _read_active_mission() -> Optional[Dict[str, Any]]:
    if not ACTIVE_MISSION_FILE.exists():
        return None
    try:
        data = json.loads(ACTIVE_MISSION_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


@app.post("/api/drone/missions")
def api_create_drone_mission(f: DroneMissionForm) -> Dict[str, Any]:
    desc = f.description.strip()
    if not desc:
        return {"ok": False, "error": "description_required"}
    tlat: Optional[float] = float(f.target_lat) if f.target_lat is not None else None
    tlon: Optional[float] = float(f.target_lon) if f.target_lon is not None else None
    now_iso = datetime.now(TZ_LOCAL).isoformat(timespec="seconds")

    inc_uid: Optional[str] = f.incident_uid if valid_uid(f.incident_uid) else None
    if f.sos_id is not None:
        with _SOS_LOCK:
            for r in _read_local_sos():
                if _sos_matches(r, f.sos_id, None):
                    if inc_uid is None:
                        inc_uid = r.get("incident_uid") or r.get("uid")
                    if tlat is None and r.get("lat") is not None:
                        tlat = float(r["lat"])
                    if tlon is None and r.get("lon") is not None:
                        tlon = float(r["lon"])
                    break
    if (tlat is None or tlon is None) and inc_uid:
        inc_rec = INCIDENTS.get(inc_uid)
        if inc_rec and inc_rec.get("lat") is not None and inc_rec.get("lon") is not None:
            tlat = float(inc_rec["lat"])
            tlon = float(inc_rec["lon"])
    has_target = tlat is not None and tlon is not None

    with _MISSIONS_LOCK:
        local_missions = _read_local_missions()
        for m in local_missions:
            if m.get("status") == "searching":
                m["status"] = "superseded"
                m["updated_at"] = now_iso
        mission_id = max([int(m.get("id") or 0) for m in local_missions] + [0]) + 1

        db_url = _get_db_url()
        if db_url:
            try:
                import psycopg2
                conn = psycopg2.connect(db_url, connect_timeout=3)
                try:
                    _ensure_rescue_tables(conn)
                    with conn.cursor() as cur:
                        cur.execute("UPDATE drone_missions SET status = 'superseded', updated_at = NOW() WHERE status = 'searching';")
                        cur.execute(
                            """
                            INSERT INTO drone_missions (sos_id, rescuer, description, target_lat, target_lon, status, incident_uid)
                            VALUES (%s, %s, %s, %s, %s, 'searching', %s)
                            RETURNING id;
                            """,
                            (f.sos_id, f.rescuer, desc, tlat, tlon, inc_uid),
                        )
                        row = cur.fetchone()
                        if row:
                            mission_id = int(row[0])
                        if f.sos_id is not None:
                            cur.execute(
                                """
                                UPDATE sos_alerts
                                SET status = 'searching', search_query = %s, assigned_rescuer = %s
                                WHERE id = %s AND status NOT IN ('resolved', 'closed', 'found');
                                """,
                                (desc, f.rescuer, f.sos_id),
                            )
                    conn.commit()
                finally:
                    conn.close()
            except Exception:
                pass

        mission = {
            "id": mission_id,
            "sos_id": f.sos_id,
            "incident_uid": inc_uid,
            "rescuer": f.rescuer,
            "description": desc,
            "target_lat": round(tlat, 5) if has_target and tlat is not None else None,
            "target_lon": round(tlon, 5) if has_target and tlon is not None else None,
            "loc_kind": "sector_center" if has_target else "unknown",
            "location_is_estimate": True,
            "status": "searching",
            "created_at": now_iso,
            "updated_at": now_iso,
        }
        local_missions.insert(0, mission)
        _write_json_atomic(LOCAL_MISSIONS_FILE, local_missions[:50])

        if f.sos_id is not None:
            sos_changed = False
            with _SOS_LOCK:
                local_sos = _read_local_sos()
                for r in local_sos:
                    if _sos_matches(r, f.sos_id, None):
                        if _SOS_RANK.get(str(r.get("status") or "new"), 0) < _SOS_RANK["searching"]:   # never go back
                            r["status"] = "searching"
                        r["search_query"] = desc
                        r["assigned_rescuer"] = f.rescuer
                        sos_changed = True
                if sos_changed:
                    _write_local_sos(local_sos)

        if inc_uid:
            try:
                INCIDENTS.update(inc_uid, status="searching", mission_id=mission_id)
            except Exception:
                pass

        _write_json_atomic(ACTIVE_MISSION_FILE, mission)
        # New mission -> stale cell marks of the previous one must not leak. Only an existing file is reset
        # (the first real mark creates it), main.py stays the single writer.
        with _CELLS_LOCK:
            if ACTIVE_CELLS_FILE.exists():
                _write_cells_file(mission_id, inc_uid, None, {})
    return {"ok": True, "dispatched_to_drone": True, "mission": mission}


@app.post("/api/drone/missions/{mission_id}/stop")
def api_stop_drone_mission(mission_id: int) -> Any:
    now_iso = datetime.now(TZ_LOCAL).isoformat(timespec="seconds")
    with _MISSIONS_LOCK:
        active = _read_active_mission()
        local_missions = _read_local_missions()
        target = next((m for m in local_missions if int(m.get("id") or 0) == mission_id), None)
        if active is not None and int(active.get("id") or 0) != mission_id:
            return JSONResponse({"ok": False, "error": "mission_not_active"}, status_code=409)
        if target is not None and target.get("status") not in ("searching", "matched", "stopped"):
            return JSONResponse({"ok": False, "error": "mission_not_active"}, status_code=409)

        db_url = _get_db_url()
        if db_url:
            try:
                import psycopg2
                conn = psycopg2.connect(db_url, connect_timeout=3)
                try:
                    _ensure_rescue_tables(conn)
                    with conn.cursor() as cur:
                        cur.execute(
                            "UPDATE drone_missions SET status = 'stopped', updated_at = NOW() WHERE id = %s;",
                            (mission_id,),
                        )
                    conn.commit()
                finally:
                    conn.close()
            except Exception:
                pass

        for m in local_missions:
            if int(m.get("id") or 0) == mission_id:
                m["status"] = "stopped"
                m["updated_at"] = now_iso
        _write_json_atomic(LOCAL_MISSIONS_FILE, local_missions[:50])

        if active is not None and int(active.get("id") or 0) == mission_id:
            active["status"] = "stopped"
            active["updated_at"] = now_iso
            _write_json_atomic(ACTIVE_MISSION_FILE, active)
    return {"ok": True}


@app.get("/api/drone/state")
def api_drone_state() -> Dict[str, Any]:
    active_mission: Optional[Dict[str, Any]] = None
    if ACTIVE_MISSION_FILE.exists():
        try:
            active_mission = json.loads(ACTIVE_MISSION_FILE.read_text(encoding="utf-8"))
        except Exception:
            active_mission = None

    telemetry: Dict[str, Any] = {"online": False}
    if TELEMETRY_FILE.exists():
        try:
            telem = json.loads(TELEMETRY_FILE.read_text(encoding="utf-8"))
            if isinstance(telem, dict):
                telemetry = telem
                telemetry["online"] = (time.time() - float(telemetry.get("updated_epoch", 0))) < 5.0
        except Exception:
            telemetry = {"online": False}

    missions: List[Dict[str, Any]] = []
    matches: List[Dict[str, Any]] = []
    db_url = _get_db_url()
    if db_url:
        try:
            import psycopg2
            import psycopg2.extras
            conn = psycopg2.connect(db_url, connect_timeout=3)
            try:
                _ensure_rescue_tables(conn)
                with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                    cur.execute("SELECT * FROM drone_missions ORDER BY id DESC LIMIT 15;")
                    for r in cur.fetchall():
                        d = dict(r)
                        for kf in ("created_at", "updated_at"):
                            if hasattr(d.get(kf), "isoformat"):
                                d[kf] = d[kf].isoformat()
                        missions.append(d)
                    cur.execute(
                        """
                        SELECT id, detected_at, description, confidence, reason, provider,
                               lat, lon, maps_url, photo_mime, photo_base64, cell_id, loc_kind, incident_uid
                        FROM person_matches
                        ORDER BY detected_at DESC, id DESC
                        LIMIT 24;
                        """
                    )
                    for r in cur.fetchall():
                        d = dict(r)
                        if hasattr(d.get("detected_at"), "isoformat"):
                            d["detected_at"] = d["detected_at"].isoformat()
                        matches.append(d)
            finally:
                conn.close()
        except Exception:
            pass

    if not missions:
        missions = _read_local_missions()[:15]

    if not matches and ESP32_ALERTS_FILE.exists():
        try:
            raw_alerts = json.loads(ESP32_ALERTS_FILE.read_text(encoding="utf-8"))
            if isinstance(raw_alerts, list):
                for idx, item in enumerate(reversed(raw_alerts[-24:]), start=1):
                    coords = item.get("coordinates") or {}
                    loc = item.get("location") if isinstance(item.get("location"), dict) else {}
                    p_b64 = None
                    p_path = item.get("photo_path")
                    if p_path:
                        pp = Path(str(p_path).replace("\\", "/"))
                        if not pp.exists() and not pp.is_absolute():
                            cand_pp = ESP32_ALERTS_FILE.parent / pp
                            if cand_pp.exists():
                                pp = cand_pp
                            elif (ESP32_DIR / pp).exists():
                                pp = ESP32_DIR / pp
                        if pp.exists():
                            try:
                                p_b64 = base64.b64encode(pp.read_bytes()).decode("ascii")
                            except Exception:
                                p_b64 = None
                    raw_lat = coords.get("lat")
                    raw_lon = coords.get("lon")
                    has_c = raw_lat is not None and raw_lon is not None
                    raw_kind = loc.get("kind", item.get("loc_kind"))
                    cell_id_val = loc.get("cell_id", item.get("cell_id"))
                    if not raw_kind:
                        raw_kind = "cell" if cell_id_val else ("sector_center" if has_c else "unknown")
                    matches.append({
                        "id": item.get("neon_id") or idx,
                        "detected_at": item.get("timestamp") or "",
                        "description": item.get("description") or "",
                        "confidence": int(item.get("confidence") or 0),
                        "reason": item.get("reason") or "",
                        "provider": item.get("provider") or "AI",
                        "lat": float(raw_lat) if has_c else None,
                        "lon": float(raw_lon) if has_c else None,
                        "maps_url": coords.get("maps_url") or "",
                        "photo_mime": "image/jpeg",
                        "photo_base64": p_b64,
                        "cell_id": cell_id_val,
                        "loc_kind": raw_kind,
                        "incident_uid": item.get("incident_uid"),
                    })
        except Exception:
            pass

    if active_mission is not None:
        matched_flag = active_mission.get("status") == "matched"
        if not matched_flag and active_mission.get("status") == "searching" and active_mission.get("updated_at"):
            def _parse_ts_utc(raw: Any) -> Optional[datetime]:
                s = str(raw or "").strip()
                if not s:
                    return None
                if s.endswith("Z"):
                    s = s[:-1] + "+00:00"
                try:
                    dt = datetime.fromisoformat(s)
                except ValueError:
                    return None
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)

            m_dt = _parse_ts_utc(active_mission["updated_at"])
            if m_dt is not None:
                for mt in matches:
                    d_dt = _parse_ts_utc(mt.get("detected_at"))
                    if d_dt is not None and d_dt >= m_dt:
                        matched_flag = True
                        break
        active_mission["match_found"] = matched_flag

    for mt in matches:
        # A finding has no GPS (ESP32-CAM): its place is a search cell / the sector centre, i.e. an ESTIMATE.
        has_mt_c = mt.get("lat") is not None and mt.get("lon") is not None
        mt["loc_kind"] = mt.get("loc_kind") or ("cell" if mt.get("cell_id") else ("sector_center" if has_mt_c else "unknown"))
        mt["cell_id"] = mt.get("cell_id")
        mt["location_is_estimate"] = mt["loc_kind"] != "exact"

    cells_doc = _read_cells_file()
    cur_id = int(active_mission.get("id") or 0) if isinstance(active_mission, dict) else None
    if cells_doc is not None and cur_id is not None and int(cells_doc.get("mission_id") or 0) != cur_id:
        cells_doc = None     # marks of an older mission
    return {
        "ok": True,
        "active_mission": active_mission,
        "telemetry": telemetry,
        "missions": missions,
        "matches": matches,
        "cells": dict(cells_doc.get("cells") or {}) if cells_doc else {},
        "cells_current": cells_doc.get("current") if cells_doc else None,
    }


CELL_STATES = ("flying", "done", "skipped")
_CELL_ID_RE = re.compile(r"^C\d{2,4}$")
_CELLS_LOCK = threading.Lock()


def _read_cells_file() -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(ACTIVE_CELLS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _write_cells_file(mission_id: int, incident_uid: Optional[str], current: Optional[Dict[str, Any]],
                      cells: Dict[str, str]) -> None:
    """The ONLY writer of esp32_cam_usb/active_cells.json (atomic: tmp + os.replace)."""
    _write_json_atomic(ACTIVE_CELLS_FILE, {
        "mission_id": mission_id,
        "incident_uid": incident_uid,
        "updated_at": datetime.now(TZ_LOCAL).isoformat(timespec="seconds"),
        "current": current,
        "cells": cells,
    })


@app.post("/api/drone/missions/{mission_id}/cell")
def api_drone_mission_cell(mission_id: int, f: CellMarkForm) -> Any:
    """Pilot/assistant marks a search cell: flying -> done | skipped.  Honest record: "the pilot said so at T"."""
    if f.state not in CELL_STATES:
        return JSONResponse({"ok": False, "error": "invalid_state"}, status_code=400)
    if not _CELL_ID_RE.match(f.cell_id):
        return JSONResponse({"ok": False, "error": "invalid_cell_id"}, status_code=400)
    with _MISSIONS_LOCK:
        active = _read_active_mission()
        mission = next((m for m in _read_local_missions() if int(m.get("id") or 0) == mission_id), None)
        if mission is None and active is not None and int(active.get("id") or 0) == mission_id:
            mission = active
        if mission is None:
            return JSONResponse({"ok": False, "error": "mission_not_found"}, status_code=404)
        if (
            (active is not None and int(active.get("id") or 0) != mission_id)
            or mission.get("status") not in ("searching", "matched")
            or (active is not None and active.get("status") not in ("searching", "matched"))
        ):
            return JSONResponse({"ok": False, "error": "mission_not_active"}, status_code=409)
        m_inc_uid = mission.get("incident_uid")
        if f.incident_uid is not None and f.incident_uid != m_inc_uid:
            return JSONResponse({"ok": False, "error": "incident_uid_mismatch"}, status_code=409)
        inc_uid = m_inc_uid or (f.incident_uid if valid_uid(f.incident_uid) else None)
        now = datetime.now(TZ_LOCAL).isoformat(timespec="seconds")
        with _CELLS_LOCK:
            doc = _read_cells_file() or {}
            cells_map: Dict[str, str] = dict(doc.get("cells") or {}) if int(doc.get("mission_id") or 0) == mission_id else {}
            cells_map[f.cell_id] = f.state
            # `current` = the last mark (also after done/skipped: the drone may still attribute a frame taken
            # within a few seconds of "done"); null only before the first mark of this mission.
            current = {"cell_id": f.cell_id, "state": f.state, "marked_at": now}
            _write_cells_file(mission_id, inc_uid, current, cells_map)
    return {"ok": True, "mission_id": mission_id, "incident_uid": inc_uid, "current": current, "cells": cells_map}


@app.post("/api/incidents")
def api_incident_create(f: IncidentForm) -> Any:
    """Open (like /api/sos/send), idempotent by uid: the same uid again never creates a second incident."""
    if f.kind not in ("sos", "lost", "drill"):
        return JSONResponse({"ok": False, "error": "invalid_kind"}, status_code=400)
    if f.uid is not None and not valid_uid(f.uid):
        return JSONResponse({"ok": False, "error": "bad_uid"}, status_code=400)
    if f.zone is not None and len(json.dumps(f.zone, ensure_ascii=False)) > 20000:
        return JSONResponse({"ok": False, "error": "zone_too_large"}, status_code=400)
    rec, created = INCIDENTS.create(
        f.uid, f.kind, lat=f.lat, lon=f.lon, people=f.people, vehicle=f.vehicle, note=f.note,
        sos_id=f.sos_id, mission_id=f.mission_id, best_match_id=f.best_match_id, zone=f.zone,
    )
    # An open endpoint must not leak what others typed: the caller already knows what it sent.
    return {"ok": True, "uid": rec["uid"], "created": created, "incident": public_view(rec)}


@app.get("/api/incidents")
def api_incident_list() -> Dict[str, Any]:
    """Shift token required (middleware). Neon + local merged, one row per uid."""
    return {"ok": True, "incidents": [full_view(r) for r in INCIDENTS.list()]}


@app.get("/api/incidents/{uid}")
def api_incident_get(uid: str) -> Any:
    """Open: a tourist polls the status of their own incident. Status only, no coordinates or notes."""
    rec = INCIDENTS.get(uid) if valid_uid(uid) else None
    if rec is None:
        return JSONResponse({"ok": False, "error": "not_found"}, status_code=404)
    return {"ok": True, "incident": public_view(rec)}


@app.patch("/api/incidents/{uid}")
def api_incident_patch(uid: str, f: IncidentPatchForm) -> Any:
    if f.status not in INCIDENT_STATUSES:
        return JSONResponse({"ok": False, "error": "invalid_status"}, status_code=400)
    rec, changed = INCIDENTS.set_status(uid, f.status) if valid_uid(uid) else (None, False)
    if rec is None:
        return JSONResponse({"ok": False, "error": "not_found"}, status_code=404)
    if rec.get("status") == "closed":
        _stop_mission_of_incident(uid)
    return {"ok": True, "applied": changed, "incident": rec}


def _stop_mission_of_incident(uid: str) -> None:
    """Инцидент закрыт («Спасён») -> активная миссия этого инцидента останавливается.
    Иначе пульт, нить и 3D продолжали бы показывать «Дрон ищет» по уже закрытому вызову."""
    active = _read_active_mission()
    if active and active.get("incident_uid") == uid and active.get("status") in ("searching", "matched"):
        try:
            api_stop_drone_mission(int(active.get("id") or 0))
        except Exception:
            pass


@app.get("/api/incidents/{uid}/cells")
def api_incident_cells(uid: str, radius_m: float = 150, profile: str = "esp32cam") -> Any:
    if profile not in cellslib.PROFILES:
        return JSONResponse({"ok": False, "error": "unknown_profile", "profiles": sorted(cellslib.PROFILES)}, status_code=400)
    if not (20 <= radius_m <= 1000):
        return JSONResponse({"ok": False, "error": "radius_out_of_range", "min": 20, "max": 1000}, status_code=400)
    rec = INCIDENTS.get(uid) if valid_uid(uid) else None
    if rec is None:
        return JSONResponse({"ok": False, "error": "not_found"}, status_code=404)
    if rec.get("lat") is None or rec.get("lon") is None:
        return JSONResponse({"ok": False, "error": "coords_required"}, status_code=400)
    return {"uid": uid, "ok": True, **_cells_payload(float(rec["lat"]), float(rec["lon"]), radius_m, profile)}


def _cells_payload(lat: float, lon: float, radius_m: float, profile: str) -> Dict[str, Any]:
    p = cellslib.get_profile(profile)
    cs = cellslib.make_cells(lat, lon, radius_m, profile)
    packs = cellslib.pack_batteries(cs, profile)
    per_batt = len(packs[0]["cells"]) if packs else 0
    total_s = sum(b["time_s"] for b in packs)
    out_cells = [
        {"id": c["id"], "center": c["center"], "size_m": c["size_m"], "bounds": c["bounds"],
         "order": c["order"], "battery": c["battery"]}
        for c in sorted(cs, key=lambda c: c["order"])
    ]
    batteries_detail = [
        {"n": b["n"], "cells": b["cells"], "time_s": b["time_s"], "mean_dist_m": b["mean_dist_m"],
         "relocate_landing": b["relocate_landing"],
         "landing": cellslib.xy_to_latlon(lat, lon, b["landing_xy_m"][0], b["landing_xy_m"][1])}
        for b in packs
    ]
    return {
        "profile": profile,
        "camera": dict(p),
        "assumptions": [
            f"Все параметры профиля — {cellslib.ASSUMPTION}.",
            f"Кадр на земле {p['frame_m'][0]}x{p['frame_m'][1]} м: угол {p.get('fov_diag_deg', '—')}° по диагонали, "
            f"кадр {p['aspect']}, камера смотрит вниз — не подтверждено.",
            f"Шаг прохода {p['lane_m']} м = {p['lane_step_factor']}·ширина кадра (перекрытие ~{p['lane_overlap_pct']} %).",
            f"Скорость {p['speed_m_s']} м/с, разворот {p['turn_s']} с, бюджет батареи {p['battery_budget_min']} мин "
            f"из ~{p['battery_nominal_min']} — не измерено.",
            "Время и число батарей — оценка; поле (замер кадра и облёт) может её изменить.",
        ],
        "cells": out_cells,
        "batteries": len(packs),
        "batteries_detail": batteries_detail,
        "home": [round(lat, 6), round(lon, 6)],
        "coverage": {
            "radius_m": radius_m,
            "cells_total": len(cs),
            "cells_per_battery": per_batt,
            "covered_by_one_battery_radius_m": cellslib.equivalent_covered_radius_m(per_batt, p, radius_m),
            "est_flight_min_total": round(total_s / 60.0),
        },
        "note": ("Оценка, не измерено в поле. Дрон закрывает ближние ячейки, а не весь круг: «покрыто» не значит "
                 "«проверено» (вероятность обнаружения за проход не измерена). Положение находки — ячейка, "
                 "которую отметил пилот, а не GPS."),
    }


@app.get("/api/checkin")
def api_checkin() -> Dict[str, Any]:
    return load_checkin() or {}


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    html = (BASE / "web" / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


if __name__ == "__main__":
    _host = os.environ.get("SAFETRIP_HOST", "127.0.0.1").strip() or "127.0.0.1"
    _port = int(os.environ.get("SAFETRIP_PORT", "8000") or 8000)
    if _host not in ("127.0.0.1", "localhost", "::1") and not auth.auth_enabled():
        print("WARNING: listening on a non-loopback address with SAFETRIP_AUTH=0 - the rescue API is open to the LAN")
    uvicorn.run(app, host=_host, port=_port)
