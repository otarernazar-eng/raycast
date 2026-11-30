"""SafeTrip Mangystau — offline web app (phone-style UI) on top of the `safetrip` engine.

Run:  python main.py   ->  http://127.0.0.1:8000     (no internet needed once tiles are cached)
"""

from __future__ import annotations

import base64
import io
import json
import os
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
import uvicorn
from fastapi import FastAPI, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

from safetrip.assess import DISCLAIMER, Mitigations, assess_trip  # noqa: E402
from safetrip.geo import Graph  # noqa: E402
from safetrip.kb import DATA_DIR, KnowledgeBase  # noqa: E402
from safetrip.qa import Assistant, resolve_source  # noqa: E402
from safetrip.slm import get_local_slm  # noqa: E402
from safetrip.sos import load_checkin, make_sos  # noqa: E402
from safetrip.sun import TZ_LOCAL  # noqa: E402

STATIC = BASE / "static"
TILES = STATIC / "tiles"
LOCAL_TILES = DATA_DIR / "local" / "tiles_cache"
ESP32_DIR = BASE.parent / "esp32_cam_usb"
ACTIVE_MISSION_FILE = ESP32_DIR / "active_mission.json"
TELEMETRY_FILE = ESP32_DIR / "drone_telemetry.json"
ESP32_ALERTS_FILE = ESP32_DIR / "alerts.json"
LOCAL_MISSIONS_FILE = DATA_DIR / "local" / "drone_missions.json"
SEED_MARKER_FILE = DATA_DIR / "local" / ".seeded_demo_sos"
_ESRI_BACKOFF_UNTIL: float = 0.0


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

app = FastAPI(title="SafeTrip Mangystau")
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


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
    lat: Optional[float] = None
    lon: Optional[float] = None
    people: int = 2
    vehicle: str = "4WD"
    water_l: float = 8
    incident: str = ""
    return_deadline: Optional[str] = None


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
    return {"date": "2026-11-30", "places": places, "edges": edges, "disclaimer": DISCLAIMER}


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


@app.post("/api/ask")
def api_ask(f: AskForm) -> Dict[str, Any]:
    ctx: Dict[str, Any] = {"trip_id": "APP"}
    if f.node:
        ctx["node"] = f.node
    if f.target:
        ctx["target"] = f.target
    if f.now:
        ctx["now"] = f.now if "+" in f.now[10:] else f.now + "+05:00"
    res = ASSISTANT.ask({"qid": "app", "lang": f.lang, "question": f.question, "context": ctx}, use_slm=f.use_slm)
    CALC_REGISTRY.update(res.get("calc") or {})
    return res


@app.get("/api/slm/status")
def api_slm_status() -> Dict[str, Any]:
    return get_local_slm().status()


@app.get("/api/source")
def api_source(ref: str, lang: str = "ru") -> Any:
    src = resolve_source(ref, KB, lang, CALC_REGISTRY)
    if not src:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return src


@app.post("/api/sos")
def api_sos(f: SosForm) -> Dict[str, Any]:
    return make_sos(f.lat, f.lon, f.people, f.vehicle, f.water_l, f.incident or "Need help", f.return_deadline)


@app.get("/api/locate")
def api_locate() -> Dict[str, Any]:
    """Best-effort offline-safe geolocation lookup (IP geolocation when online, Aktau fallback when offline)."""
    try:
        r = requests.get("http://ip-api.com/json/?fields=status,lat,lon,city", timeout=2.5)
        if r.status_code == 200:
            data = r.json()
            if data.get("status") == "success":
                lat, lon = float(data["lat"]), float(data["lon"])
                if 41.0 <= lat <= 46.5 and 49.5 <= lon <= 56.5:
                    return {"lat": round(lat, 5), "lon": round(lon, 5), "source": str(data.get("city") or "ip")}
    except Exception:
        pass
    return {"lat": 43.6532, "lon": 51.1975, "source": "fallback"}


def _write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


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


def _ensure_rescue_tables(conn: Any) -> None:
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
            """
        )
    conn.commit()


def _sync_sos_neon(rec: Dict[str, Any]) -> Optional[int]:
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
                    INSERT INTO sos_alerts (lat, lon, maps_url, people, vehicle, water_l, return_deadline, incident, sms_text, status, search_query, assigned_rescuer)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id;
                    """,
                    (
                        rec["lat"], rec["lon"], rec["maps_url"], rec["people"],
                        rec["vehicle"], rec["water_l"], rec.get("return_deadline"),
                        rec["incident"], rec["text"],
                        rec.get("status", "new"), rec.get("search_query"), rec.get("assigned_rescuer"),
                    ),
                )
                row = cur.fetchone()
            conn.commit()
            return int(row[0]) if row else None
        finally:
            conn.close()
    except Exception:
        return None


def _read_local_sos() -> List[Dict[str, Any]]:
    dispatch_file = DATA_DIR / "local" / "sos_dispatches.jsonl"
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
    dispatch_file = DATA_DIR / "local" / "sos_dispatches.jsonl"
    dispatch_file.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + ("\n" if rows else "")
    dispatch_file.write_text(text, encoding="utf-8")


def _normalize_sos_row(r: Dict[str, Any]) -> Dict[str, Any]:
    lat = r.get("lat")
    lon = r.get("lon")
    created_at = r.get("created_at")
    if hasattr(created_at, "isoformat"):
        created_at = created_at.isoformat()
    sid = r.get("id") or r.get("dispatch_id")
    return {
        "id": int(sid) if sid is not None else 0,
        "created_at": created_at or "",
        "lat": float(lat) if lat is not None else 43.6532,
        "lon": float(lon) if lon is not None else 51.1975,
        "maps_url": r.get("maps_url") or f"https://maps.google.com/?q={float(lat or 43.6532):.5f},{float(lon or 51.1975):.5f}",
        "people": int(r.get("people") or 1),
        "vehicle": str(r.get("vehicle") or "4WD"),
        "water_l": float(r.get("water_l") or 0),
        "return_deadline": r.get("return_deadline"),
        "incident": str(r.get("incident") or "Need help"),
        "sms_text": str(r.get("sms_text") or r.get("text") or ""),
        "status": str(r.get("status") or "new"),
        "search_query": r.get("search_query"),
        "assigned_rescuer": r.get("assigned_rescuer"),
    }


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
                new_local.append(rec)
            _write_local_sos(new_local)
        SEED_MARKER_FILE.parent.mkdir(parents=True, exist_ok=True)
        SEED_MARKER_FILE.write_text(datetime.now(TZ_LOCAL).isoformat(timespec="seconds"), encoding="utf-8")
    except Exception:
        pass


class LoginForm(BaseModel):
    role: str
    name: str = ""
    code: str = ""


class SosPatchForm(BaseModel):
    status: str
    assigned_rescuer: Optional[str] = None
    search_query: Optional[str] = None


class DroneMissionForm(BaseModel):
    description: str
    sos_id: Optional[int] = None
    target_lat: Optional[float] = None
    target_lon: Optional[float] = None
    rescuer: str = "ДЧС-112"


@app.post("/api/auth/login")
def api_auth_login(f: LoginForm) -> Dict[str, Any]:
    role = f.role.strip().lower()
    if role not in ("tourist", "rescuer"):
        return {"ok": False, "error": "invalid_role"}
    if role == "rescuer":
        code = f.code.strip()
        if code not in ("", "1120", "112", "admin"):
            return {"ok": False, "error": "invalid_code"}
    default_name = "Спасатель ДЧС-112" if role == "rescuer" else "Турист"
    return {"ok": True, "role": role, "name": f.name.strip() or default_name}


@app.post("/api/sos/send")
def api_sos_send(f: SosForm) -> Dict[str, Any]:
    sos_res = make_sos(f.lat, f.lon, f.people, f.vehicle, f.water_l, f.incident or "Need help", f.return_deadline)
    if not sos_res.get("ready"):
        return sos_res
    lat, lon = float(f.lat), float(f.lon)  # type: ignore[arg-type]
    maps_url = f"https://maps.google.com/?q={lat:.5f},{lon:.5f}"
    created_at = datetime.now(TZ_LOCAL).isoformat(timespec="seconds")
    existing = _read_local_sos()
    next_id = max([int(x.get("id") or x.get("dispatch_id") or 0) for x in existing] + [0]) + 1
    record = {
        "dispatch_id": next_id,
        "id": next_id,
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
    }
    neon_id = _sync_sos_neon(record)
    neon_saved = neon_id is not None
    if neon_id is not None:
        record["id"] = neon_id
        record["dispatch_id"] = neon_id
    existing.append(record)
    _write_local_sos(existing)
    return {
        **sos_res,
        "sent": True,
        "dispatch_id": record["dispatch_id"],
        "neon_saved": neon_saved,
        "maps_url": maps_url,
        "created_at": created_at,
    }


@app.get("/api/rescue/sos")
def api_rescue_sos() -> Dict[str, Any]:
    _seed_initial_sos_if_needed()
    alerts: List[Dict[str, Any]] = []
    db_url = _get_db_url()
    if db_url:
        try:
            import psycopg2
            import psycopg2.extras
            conn = psycopg2.connect(db_url, connect_timeout=3)
            try:
                _ensure_rescue_tables(conn)
                with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                    cur.execute("SELECT * FROM sos_alerts ORDER BY id DESC LIMIT 100;")
                    alerts = [_normalize_sos_row(dict(r)) for r in cur.fetchall()]
            finally:
                conn.close()
        except Exception:
            alerts = []
    if not alerts:
        local_rows = _read_local_sos()
        alerts = [_normalize_sos_row(r) for r in reversed(local_rows)]
    return {"ok": True, "alerts": alerts}


@app.patch("/api/rescue/sos/{sos_id}")
def api_rescue_sos_patch(sos_id: int, f: SosPatchForm) -> Dict[str, Any]:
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
                        WHERE id = %s;
                        """,
                        (f.status, f.assigned_rescuer, f.search_query, sos_id),
                    )
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass
    local_rows = _read_local_sos()
    changed = False
    for r in local_rows:
        rid = int(r.get("id") or r.get("dispatch_id") or 0)
        if rid == sos_id:
            r["status"] = f.status
            if f.assigned_rescuer is not None:
                r["assigned_rescuer"] = f.assigned_rescuer
            if f.search_query is not None:
                r["search_query"] = f.search_query
            changed = True
    if changed:
        _write_local_sos(local_rows)
    return {"ok": True}


def _read_local_missions() -> List[Dict[str, Any]]:
    if not LOCAL_MISSIONS_FILE.exists():
        return []
    try:
        data = json.loads(LOCAL_MISSIONS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


@app.post("/api/drone/missions")
def api_create_drone_mission(f: DroneMissionForm) -> Dict[str, Any]:
    desc = f.description.strip()
    if not desc:
        return {"ok": False, "error": "description_required"}
    tlat = float(f.target_lat) if f.target_lat is not None else 43.6532
    tlon = float(f.target_lon) if f.target_lon is not None else 51.1975
    now_iso = datetime.now(TZ_LOCAL).isoformat(timespec="seconds")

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
                        INSERT INTO drone_missions (sos_id, rescuer, description, target_lat, target_lon, status)
                        VALUES (%s, %s, %s, %s, %s, 'searching')
                        RETURNING id;
                        """,
                        (f.sos_id, f.rescuer, desc, tlat, tlon),
                    )
                    row = cur.fetchone()
                    if row:
                        mission_id = int(row[0])
                    if f.sos_id is not None:
                        cur.execute(
                            """
                            UPDATE sos_alerts
                            SET status = 'searching', search_query = %s, assigned_rescuer = %s
                            WHERE id = %s;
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
        "rescuer": f.rescuer,
        "description": desc,
        "target_lat": round(tlat, 5),
        "target_lon": round(tlon, 5),
        "status": "searching",
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    local_missions.insert(0, mission)
    _write_json_atomic(LOCAL_MISSIONS_FILE, local_missions[:50])

    if f.sos_id is not None:
        local_sos = _read_local_sos()
        sos_changed = False
        for r in local_sos:
            if int(r.get("id") or r.get("dispatch_id") or 0) == f.sos_id:
                r["status"] = "searching"
                r["search_query"] = desc
                r["assigned_rescuer"] = f.rescuer
                sos_changed = True
        if sos_changed:
            _write_local_sos(local_sos)

    _write_json_atomic(ACTIVE_MISSION_FILE, mission)
    return {"ok": True, "dispatched_to_drone": True, "mission": mission}


@app.post("/api/drone/missions/{mission_id}/stop")
def api_stop_drone_mission(mission_id: int) -> Dict[str, Any]:
    now_iso = datetime.now(TZ_LOCAL).isoformat(timespec="seconds")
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

    local_missions = _read_local_missions()
    for m in local_missions:
        if int(m.get("id") or 0) == mission_id:
            m["status"] = "stopped"
            m["updated_at"] = now_iso
    _write_json_atomic(LOCAL_MISSIONS_FILE, local_missions[:50])

    if ACTIVE_MISSION_FILE.exists():
        try:
            active = json.loads(ACTIVE_MISSION_FILE.read_text(encoding="utf-8"))
            if int(active.get("id") or 0) == mission_id or active.get("status") == "searching":
                active["status"] = "stopped"
                active["updated_at"] = now_iso
                _write_json_atomic(ACTIVE_MISSION_FILE, active)
        except Exception:
            pass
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
                               lat, lon, maps_url, photo_mime, photo_base64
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
                    p_b64 = None
                    p_path = item.get("photo_path")
                    if p_path:
                        pp = Path(p_path)
                        if pp.exists():
                            try:
                                p_b64 = base64.b64encode(pp.read_bytes()).decode("ascii")
                            except Exception:
                                p_b64 = None
                    matches.append({
                        "id": item.get("neon_id") or idx,
                        "detected_at": item.get("timestamp") or "",
                        "description": item.get("description") or "",
                        "confidence": int(item.get("confidence") or 0),
                        "reason": item.get("reason") or "",
                        "provider": item.get("provider") or "AI",
                        "lat": float(coords.get("lat") or 43.6532),
                        "lon": float(coords.get("lon") or 51.1975),
                        "maps_url": coords.get("maps_url") or "",
                        "photo_mime": "image/jpeg",
                        "photo_base64": p_b64,
                    })
        except Exception:
            pass

    if active_mission is not None:
        matched_flag = active_mission.get("status") == "matched"
        if not matched_flag and active_mission.get("status") == "searching" and active_mission.get("updated_at"):
            m_ts = str(active_mission["updated_at"])[:19]
            for mt in matches:
                dt = str(mt.get("detected_at") or "")[:19]
                if dt >= m_ts:
                    matched_flag = True
                    break
        active_mission["match_found"] = matched_flag

    return {
        "ok": True,
        "active_mission": active_mission,
        "telemetry": telemetry,
        "missions": missions,
        "matches": matches,
    }


@app.get("/api/checkin")
def api_checkin() -> Dict[str, Any]:
    return load_checkin() or {}


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    html = (BASE / "web" / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
