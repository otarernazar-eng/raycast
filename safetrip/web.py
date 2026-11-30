"""Offline-first FastAPI backend for SafeTrip Mangystau demo."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from safetrip import DATA_AS_OF
from safetrip.assess import assess_trip
from safetrip.assistant import OfflineAssistant
from safetrip.data_loader import (
    DEFAULT_DATA_DIR,
    load_geojson,
    load_mitigations,
    load_mitigations_by_code,
    load_places,
)
from safetrip.geo import RoadGraph
from safetrip.sos import generate_sos_message

ROOT = Path(__file__).resolve().parent.parent


def _resolve_static_dir() -> Path:
    """$SAFETRIP_STATIC_DIR, then ./static (cwd), then next to the package."""
    env = os.environ.get("SAFETRIP_STATIC_DIR", "").strip()
    cands = ([Path(env)] if env else []) + [Path.cwd() / "static", ROOT / "static"]
    for c in cands:
        if (c / "index.html").is_file():
            return c
    return ROOT / "static"


STATIC_DIR = _resolve_static_dir()
CHECKIN_FILE = DEFAULT_DATA_DIR / "checkin_local.json"

app = FastAPI(title="SafeTrip Mangystau (Offline)", version="1.0.0")

# Load offline bundle once at startup (zero network calls)
GRAPH = RoadGraph.from_geojson(DEFAULT_DATA_DIR / "geo" / "roads.geojson")
PLACES = load_places(DEFAULT_DATA_DIR / "kb" / "places.jsonl")
MIT_BY_FACTOR = load_mitigations(DEFAULT_DATA_DIR / "mitigations.csv")
MIT_BY_CODE = load_mitigations_by_code(DEFAULT_DATA_DIR / "mitigations.csv")
LAST_ASSESSMENTS: Dict[str, Dict[str, Any]] = {}
TRIPS_STORE: Dict[str, Dict[str, Any]] = {}
ASSISTANT = OfflineAssistant(GRAPH, PLACES, trips_by_id=TRIPS_STORE)


class AskRequest(BaseModel):
    qid: str = "Q-UI"
    lang: Optional[str] = None
    question: str
    context: Optional[Dict[str, Any]] = None


class SosRequest(BaseModel):
    lat: Optional[float] = None
    lon: Optional[float] = None
    people: int = 2
    vehicle: str = "4WD"
    water_l: float = 5.0
    incident: str = ""
    return_deadline: Optional[str] = None
    lang: str = "ru"


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/meta")
def get_meta() -> Dict[str, Any]:
    graph_nodes = sorted(GRAPH.nodes)
    nodes_info = []
    for nid in graph_nodes:
        p = PLACES.get(nid) or {}
        coords = p.get("coordinates") or list(GRAPH.node_coords.get(nid, (51.17, 43.65)))
        nodes_info.append({
            "id": nid,
            "name_ru": p.get("name_ru", nid),
            "name_kk": p.get("name_kk", nid),
            "name_en": p.get("name_en", nid),
            "type": p.get("type", "node"),
            "coordinates": coords,
        })
    return {
        "offline": True,
        "data_as_of": DATA_AS_OF,
        "places_count": len(PLACES),
        "edges_count": len(GRAPH.edges),
        "nodes": nodes_info,
        "disclaimer_ru": "Офлайн-режим. Данные актуальны на " + DATA_AS_OF + ". Фактическая обстановка на маршруте может измениться; запас хода — конкурсное приближение.",
        "disclaimer_kk": "Офлайн режим. Деректер " + DATA_AS_OF + " күніне өзекті. Жол жағдайы өзгеруі мүмкін; жүріс қоры — шамамен есептелген.",
        "disclaimer_en": "Offline mode. Data as of " + DATA_AS_OF + ". Actual steppe conditions may change; fuel range is an approximation.",
    }


@app.get("/api/map")
def get_map_layers() -> Dict[str, Any]:
    geo_dir = DEFAULT_DATA_DIR / "geo"
    return {
        "roads": load_geojson(geo_dir / "roads.geojson"),
        "sor": load_geojson(geo_dir / "sor.geojson"),
        "coverage": load_geojson(geo_dir / "coverage.geojson"),
        "cliffs": load_geojson(geo_dir / "cliffs.geojson"),
        "restricted": load_geojson(geo_dir / "restricted.geojson"),
    }


@app.post("/api/assess")
def api_assess(trip: Dict[str, Any]) -> Dict[str, Any]:
    res = assess_trip(trip, GRAPH, places=PLACES, mit_by_factor=MIT_BY_FACTOR, mit_by_code=MIT_BY_CODE)
    tid = res["trip_id"]
    LAST_ASSESSMENTS[tid] = res
    TRIPS_STORE[tid] = trip
    return res


@app.post("/api/ask")
def api_ask(req: AskRequest) -> Dict[str, Any]:
    payload = {"qid": req.qid, "question": req.question}
    if req.lang:
        payload["lang"] = req.lang
    if req.context:
        payload["context"] = req.context
    return ASSISTANT.answer(payload)


@app.get("/api/source")
def api_source(ref: str) -> Dict[str, Any]:
    """Resolve clickable citation link: kb:place:<id>#<field> or calc:<trip_id>#<part>."""
    if ref.startswith("kb:place:"):
        body = ref[len("kb:place:") :]
        pid, _, field = body.partition("#")
        place = PLACES.get(pid)
        if not place:
            raise HTTPException(status_code=404, detail=f"Place {pid} not found")
        return {"kind": "kb", "ref": ref, "place_id": pid, "field": field, "record": place}
    if ref.startswith("calc:"):
        body = ref[len("calc:") :]
        tid, _, part = body.partition("#")
        calc = LAST_ASSESSMENTS.get(tid)
        return {
            "kind": "calc",
            "ref": ref,
            "trip_id": tid,
            "part": part,
            "record": calc or {"note": f"Calculation for {tid} ({part}) computed live from road graph."},
        }
    raise HTTPException(status_code=400, detail="Unsupported citation format")


@app.post("/api/sos")
def api_sos(req: SosRequest) -> Dict[str, Any]:
    return generate_sos_message(
        lat=req.lat,
        lon=req.lon,
        people=req.people,
        vehicle=req.vehicle,
        water_l=req.water_l,
        incident=req.incident,
        return_deadline=req.return_deadline,
        lang=req.lang,
        checkin_file=CHECKIN_FILE,
    )


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
