"""Fetches real curved driving road geometries from OSRM and caches them locally in data/geo/road_paths_cache.json.

Falls back cleanly to a deterministic curved 12-point steppe track polyline when OSRM has no off-road track.
Run:  python tools/fetch_road_geometries.py
"""

from __future__ import annotations

import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Tuple

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from mangystau_catalog import ALL_PLACES  # noqa: E402

CACHE_PATH = ROOT / "data" / "geo" / "road_paths_cache.json"
ROADS_PATH = ROOT / "data" / "geo" / "roads.geojson"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def curved_steppe_track(eid: str, a: Tuple[float, float], b: Tuple[float, float], n: int = 12) -> List[List[float]]:
    """Deterministic natural curved track [lon, lat] between two points."""
    lat1, lon1 = a
    lat2, lon2 = b
    dx, dy = lon2 - lon1, lat2 - lat1
    dist = math.hypot(dx, dy) or 1e-6
    nx, ny = -dy / dist, dx / dist  # unit normal
    seed = sum(ord(c) for c in eid)
    sign = 1.0 if (seed % 2 == 0) else -1.0
    amp = min(0.06, dist * 0.08) * sign
    pts: List[List[float]] = []
    for i in range(n + 1):
        t = i / n
        wobble = math.sin(math.pi * t) * amp + math.sin(2.0 * math.pi * t) * (amp * 0.35)
        lo = lon1 + dx * t + nx * wobble
        la = lat1 + dy * t + ny * wobble
        pts.append([round(lo, 5), round(la, 5)])
    pts[0] = [round(lon1, 5), round(lat1, 5)]
    pts[-1] = [round(lon2, 5), round(lat2, 5)]
    return pts


def fetch_one(item: Tuple[str, Tuple[float, float], Tuple[float, float], float]) -> Tuple[str, List[List[float]], str]:
    eid, a, b, km = item
    la1, lo1 = a
    la2, lo2 = b
    url = f"https://router.project-osrm.org/route/v1/driving/{lo1},{la1};{lo2},{la2}?overview=simplified&geometries=geojson"
    try:
        r = requests.get(url, timeout=6, headers={"User-Agent": "SafeTripMangystau/1.0"})
        if r.status_code == 200:
            data = r.json()
            routes = data.get("routes") or []
            if routes:
                rt = routes[0]
                osrm_km = float(rt.get("distance", 0)) / 1000.0
                coords = rt.get("geometry", {}).get("coordinates") or []
                if 0.65 * km <= osrm_km <= 1.75 * km and len(coords) >= 3:
                    pts = [[round(float(c[0]), 5), round(float(c[1]), 5)] for c in coords]
                    pts.insert(0, [round(lo1, 5), round(la1, 5)])
                    pts.append([round(lo2, 5), round(la2, 5)])
                    return eid, pts, "osrm"
    except Exception:
        pass
    return eid, curved_steppe_track(eid, a, b), "curved"


def main() -> None:
    coords = {p["id"]: (p["lat"], p["lon"]) for p in ALL_PLACES}
    geo = json.loads(ROADS_PATH.read_text(encoding="utf-8"))
    jobs: List[Tuple[str, Tuple[float, float], Tuple[float, float], float]] = []
    for feat in geo.get("features", []):
        props = feat.get("properties") or {}
        eid = str(props["id"])
        if eid.endswith("R"):
            continue
        u, v = str(props["from"]), str(props["to"])
        km = float(props["length_km"])
        if u in coords and v in coords:
            jobs.append((eid, coords[u], coords[v], km))

    cache: Dict[str, List[List[float]]] = {}
    counts = {"osrm": 0, "curved": 0}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for eid, pts, mode in ex.map(fetch_one, jobs):
            cache[eid] = pts
            counts[mode] += 1

    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Cached {len(cache)} road geometries -> {CACHE_PATH} (osrm={counts['osrm']}, curved={counts['curved']})")


if __name__ == "__main__":
    main()
