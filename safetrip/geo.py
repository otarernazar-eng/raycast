"""Road graph, shortest-path routing with exact tie-breaking, and NOAA solar calculations."""

from __future__ import annotations

import heapq
import json
import math
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

TZ_AKTAU = timezone(timedelta(hours=5))

SURFACE_SPEED_KMH: Dict[str, float] = {
    "асфальт": 60.0,
    "asphalt": 60.0,
    "paved": 60.0,
    "грейдер": 40.0,
    "grader": 40.0,
    "gravel": 40.0,
    "грунт": 30.0,
    "dirt": 30.0,
    "ground": 30.0,
    "unpaved": 30.0,
    "бездорожье": 15.0,
    "offroad": 15.0,
    "off-road": 15.0,
    "off_road": 15.0,
    "track": 15.0,
}


def normalize_surface(raw: Any) -> str:
    if raw is None:
        return "грунт"
    s = str(raw).strip().lower()
    if s in ("асфальт", "asphalt", "paved"):
        return "асфальт"
    if s in ("грейдер", "grader", "gravel"):
        return "грейдер"
    if s in ("грунт", "dirt", "ground", "unpaved"):
        return "грунт"
    if s in ("бездорожье", "offroad", "off-road", "off_road", "track"):
        return "бездорожье"
    return s


def surface_speed_kmh(surface: str) -> float:
    norm = normalize_surface(surface)
    return SURFACE_SPEED_KMH.get(norm, 30.0)


def haversine_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def linestring_length_km(coords: List[List[float]]) -> float:
    if not coords or len(coords) < 2:
        return 0.0
    total = 0.0
    for i in range(len(coords) - 1):
        total += haversine_km(coords[i][0], coords[i][1], coords[i + 1][0], coords[i + 1][1])
    return total


@dataclass(frozen=True)
class Edge:
    id: str
    start_node: str
    end_node: str
    length_km: float
    surface: str
    offroad: bool = False
    requires_4wd: bool = False
    no_coverage: bool = False
    sor: bool = False
    open_terrain: bool = False
    restricted: bool = False
    coordinates: Tuple[Tuple[float, float], ...] = ()
    extra: Dict[str, Any] = field(default_factory=dict)

    @property
    def speed_kmh(self) -> float:
        return surface_speed_kmh(self.surface)

    @property
    def drive_min(self) -> float:
        return 60.0 * self.length_km / self.speed_kmh


class RoadGraph:
    """Directed road graph supporting shortest path with lexicographic edge-ID tie-breaking."""

    def __init__(self, edges: Iterable[Edge] = (), node_coords: Optional[Dict[str, Tuple[float, float]]] = None):
        self.edges: Dict[str, Edge] = {}
        self.adj: Dict[str, List[Edge]] = {}
        self.nodes: set[str] = set()
        self.node_coords: Dict[str, Tuple[float, float]] = dict(node_coords or {})
        for e in edges:
            self.add_edge(e)

    def add_edge(self, edge: Edge) -> None:
        self.edges[edge.id] = edge
        self.adj.setdefault(edge.start_node, []).append(edge)
        self.nodes.add(edge.start_node)
        self.nodes.add(edge.end_node)
        if edge.coordinates:
            self.node_coords.setdefault(edge.start_node, edge.coordinates[0])
            self.node_coords.setdefault(edge.end_node, edge.coordinates[-1])

    @classmethod
    def from_geojson(cls, path: str | Path) -> "RoadGraph":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        edges: List[Edge] = []
        node_coords: Dict[str, Tuple[float, float]] = {}

        for idx, feat in enumerate(data.get("features", [])):
            props = feat.get("properties") or {}
            geom = feat.get("geometry") or {}
            gtype = geom.get("type")

            if gtype == "Point":
                nid = str(props.get("id") or props.get("node_id") or "")
                coords = geom.get("coordinates")
                if nid and coords and len(coords) >= 2:
                    node_coords[nid] = (float(coords[0]), float(coords[1]))
                continue

            eid = str(props.get("id") or feat.get("id") or props.get("edge_id") or f"E-{idx}")
            start = str(
                props.get("from")
                or props.get("start_node")
                or props.get("from_node")
                or props.get("source")
                or props.get("u")
                or ""
            )
            end = str(
                props.get("to")
                or props.get("end_node")
                or props.get("to_node")
                or props.get("target")
                or props.get("v")
                or ""
            )
            if not start or not end:
                continue

            coords_raw = geom.get("coordinates") if gtype == "LineString" else []
            coords_tuple = tuple((float(c[0]), float(c[1])) for c in coords_raw) if coords_raw else ()

            raw_len = props.get("length_km")
            if raw_len is None:
                raw_len = props.get("distance_km")
            if raw_len is None:
                raw_len = props.get("length")
            length_km = float(raw_len) if raw_len is not None else linestring_length_km(coords_raw)

            surface = normalize_surface(props.get("surface", "грунт"))
            offroad = bool(props.get("offroad", False)) or (surface == "бездорожье")
            requires_4wd = bool(props.get("requires_4wd", False))
            no_coverage = bool(props.get("no_coverage", False))
            sor = bool(props.get("sor", False))
            open_terrain = bool(props.get("open_terrain", False))
            restricted = bool(props.get("restricted", False) or props.get("permit_required", False))

            edge = Edge(
                id=eid,
                start_node=start,
                end_node=end,
                length_km=length_km,
                surface=surface,
                offroad=offroad,
                requires_4wd=requires_4wd,
                no_coverage=no_coverage,
                sor=sor,
                open_terrain=open_terrain,
                restricted=restricted,
                coordinates=coords_tuple,
                extra={k: v for k, v in props.items() if k not in {
                    "id", "edge_id", "from", "start_node", "from_node", "source", "u",
                    "to", "end_node", "to_node", "target", "v",
                    "length_km", "distance_km", "length", "surface",
                    "offroad", "requires_4wd", "no_coverage", "sor", "open_terrain", "restricted",
                }},
            )
            edges.append(edge)

        # Deterministic adjacency ordering by edge ID
        g = cls(edges, node_coords)
        for u in g.adj:
            g.adj[u].sort(key=lambda e: e.id)
        return g

    def shortest_path(
        self,
        start: str,
        target: str,
        edge_penalty_fn=None,
    ) -> Optional[Tuple[float, List[Edge]]]:
        """Shortest directed path by length_km; ties broken lexicographically by edge ID sequence."""
        if start == target:
            return 0.0, []
        if start not in self.adj:
            return None

        # Priority queue item: (rounded_cost, edge_id_tuple, exact_cost, node, edge_list)
        pq: List[Tuple[float, Tuple[str, ...], float, str, List[Edge]]] = [
            (0.0, (), 0.0, start, [])
        ]
        best: Dict[str, Tuple[float, Tuple[str, ...]]] = {start: (0.0, ())}

        while pq:
            r_cost, id_seq, exact_cost, u, path = heapq.heappop(pq)
            if u == target:
                return exact_cost, path

            prev = best.get(u)
            if prev is not None and (r_cost, id_seq) > prev:
                continue

            for edge in self.adj.get(u, ()):
                step_cost = edge.length_km + (edge_penalty_fn(edge) if edge_penalty_fn else 0.0)
                new_exact = exact_cost + step_cost
                new_r = round(new_exact, 9)
                new_seq = id_seq + (edge.id,)
                cand = (new_r, new_seq)
                old = best.get(edge.end_node)
                if old is None or cand < old:
                    best[edge.end_node] = cand
                    heapq.heappush(pq, (new_r, new_seq, new_exact, edge.end_node, path + [edge]))

        return None

    def shortest_distances_from(self, start: str) -> Dict[str, Tuple[float, List[Edge]]]:
        """Single-source Dijkstra returning shortest (length_km, edges) to all reachable nodes."""
        pq: List[Tuple[float, Tuple[str, ...], float, str, List[Edge]]] = [
            (0.0, (), 0.0, start, [])
        ]
        best: Dict[str, Tuple[float, Tuple[str, ...]]] = {start: (0.0, ())}
        results: Dict[str, Tuple[float, List[Edge]]] = {}

        while pq:
            r_cost, id_seq, exact_cost, u, path = heapq.heappop(pq)
            prev = best.get(u)
            if prev is not None and (r_cost, id_seq) > prev:
                continue
            results[u] = (exact_cost, path)

            for edge in self.adj.get(u, ()):
                new_exact = exact_cost + edge.length_km
                new_r = round(new_exact, 9)
                new_seq = id_seq + (edge.id,)
                cand = (new_r, new_seq)
                old = best.get(edge.end_node)
                if old is None or cand < old:
                    best[edge.end_node] = cand
                    heapq.heappush(pq, (new_r, new_seq, new_exact, edge.end_node, path + [edge]))

        return results


def _solar_event_utc_minutes(d: date, lat: float, lon: float, is_sunrise: bool) -> float:
    """NOAA simplified solar sunrise/sunset algorithm returning minutes from 00:00 UTC."""
    day_of_year = d.timetuple().tm_yday
    zenith = 90.833
    lng_hour = lon / 15.0
    t = day_of_year + ((6.0 - lng_hour) / 24.0 if is_sunrise else (18.0 - lng_hour) / 24.0)

    # Sun's mean anomaly
    m = (0.9856 * t) - 3.289
    # Sun's true longitude
    l_sun = m + (1.916 * math.sin(math.radians(m))) + (0.020 * math.sin(math.radians(2 * m))) + 282.634
    l_sun = l_sun % 360.0

    # Sun's right ascension
    ra = math.degrees(math.atan(0.91764 * math.tan(math.radians(l_sun)))) % 360.0
    l_quadrant = math.floor(l_sun / 90.0) * 90.0
    ra_quadrant = math.floor(ra / 90.0) * 90.0
    ra = (ra + (l_quadrant - ra_quadrant)) / 15.0

    # Sun's declination
    sin_dec = 0.39782 * math.sin(math.radians(l_sun))
    cos_dec = math.cos(math.asin(sin_dec))

    # Sun's local hour angle
    cos_h = (
        math.cos(math.radians(zenith)) - (sin_dec * math.sin(math.radians(lat)))
    ) / (cos_dec * math.cos(math.radians(lat)))
    cos_h = max(-1.0, min(1.0, cos_h))

    if is_sunrise:
        h = (360.0 - math.degrees(math.acos(cos_h))) / 15.0
    else:
        h = math.degrees(math.acos(cos_h)) / 15.0

    local_mean_time = h + ra - (0.06571 * t) - 6.622
    ut_hours = (local_mean_time - lng_hour) % 24.0
    return ut_hours * 60.0


def compute_night_window(
    local_date: date,
    lon: float = 51.17,
    lat: float = 43.65,
    tz: timezone = TZ_AKTAU,
) -> Tuple[datetime, datetime]:
    """Compute (sunset_at on local_date, next_sunrise_at on local_date + 1) in UTC+5 (NOAA solar formula)."""
    tz_offset_min = tz.utcoffset(None).total_seconds() / 60.0
    sunset_utc_min = _solar_event_utc_minutes(local_date, lat, lon, is_sunrise=False)
    sunset_local_min = (sunset_utc_min + tz_offset_min) % 1440.0
    sunset_dt = datetime.combine(local_date, time(0, 0), tzinfo=tz) + timedelta(minutes=round(sunset_local_min))

    next_day = local_date + timedelta(days=1)
    sunrise_utc_min = _solar_event_utc_minutes(next_day, lat, lon, is_sunrise=True)
    sunrise_local_min = (sunrise_utc_min + tz_offset_min) % 1440.0
    sunrise_dt = datetime.combine(next_day, time(0, 0), tzinfo=tz) + timedelta(minutes=round(sunrise_local_min))
    return sunset_dt, sunrise_dt
