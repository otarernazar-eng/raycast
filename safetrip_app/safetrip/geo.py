"""Directed road graph loaded from GeoJSON, deterministic shortest paths, cliff distances."""

from __future__ import annotations

import heapq
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SPEED_KMH: Dict[str, float] = {"asphalt": 60.0, "grader": 40.0, "dirt": 30.0, "offroad": 15.0}

SURFACE_ALIASES: Dict[str, str] = {
    "asphalt": "asphalt", "асфальт": "asphalt",
    "grader": "grader", "грейдер": "grader",
    "dirt": "dirt", "грунт": "dirt", "ground": "dirt",
    "offroad": "offroad", "off-road": "offroad", "бездорожье": "offroad",
}

FLAG_NAMES = ("offroad", "requires_4wd", "no_coverage", "sor", "open_terrain", "restricted")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def point_to_polyline_m(lat: float, lon: float, line: List[Tuple[float, float]]) -> float:
    """Approximate minimal distance (metres) from a point to a polyline of (lat, lon)."""
    kx = 111320.0 * math.cos(math.radians(lat))
    ky = 110540.0
    best = math.inf
    for (a_lat, a_lon), (b_lat, b_lon) in zip(line, line[1:]):
        ax, ay = (a_lon - lon) * kx, (a_lat - lat) * ky
        bx, by = (b_lon - lon) * kx, (b_lat - lat) * ky
        dx, dy = bx - ax, by - ay
        seg2 = dx * dx + dy * dy
        t = 0.0 if seg2 == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / seg2))
        px, py = ax + t * dx, ay + t * dy
        best = min(best, math.hypot(px, py))
    return best


class Graph:
    def __init__(
        self,
        edges: List[Dict[str, Any]],
        coords: Dict[str, Tuple[float, float]],
        cliffs: Optional[List[List[Tuple[float, float]]]] = None,
    ) -> None:
        self.edges = edges
        self.coords = coords
        self.cliffs = cliffs or []
        self.by_id = {e["id"]: e for e in edges}
        self.adj: Dict[str, List[Dict[str, Any]]] = {}
        for e in edges:
            self.adj.setdefault(e["from"], []).append(e)
        for lst in self.adj.values():
            lst.sort(key=lambda x: x["id"])

    @classmethod
    def load(cls, path: str | Path, cliffs_path: Optional[str | Path] = None) -> "Graph":
        path = Path(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        edges: List[Dict[str, Any]] = []
        coords: Dict[str, Tuple[float, float]] = {}
        for feat in data.get("features", []):
            props = feat.get("properties") or {}
            geom = feat.get("geometry") or {}
            if geom.get("type") != "LineString":
                continue
            pts = [(float(c[1]), float(c[0])) for c in geom.get("coordinates", [])]
            u = str(props.get("from", props.get("start")))
            v = str(props.get("to", props.get("end")))
            if pts:
                coords.setdefault(u, pts[0])
                coords.setdefault(v, pts[-1])
            km = props.get("length_km")
            if km is None:
                km = sum(haversine_km(a[0], a[1], b[0], b[1]) for a, b in zip(pts, pts[1:]))
            surface = SURFACE_ALIASES.get(str(props.get("surface", "dirt")).lower(), "dirt")
            edge = {
                "id": str(props["id"]),
                "from": u,
                "to": v,
                "km": float(km),
                "surface": surface,
                "minutes": 60.0 * float(km) / SPEED_KMH[surface],
                "path": [[round(la, 5), round(lo, 5)] for la, lo in pts] if pts else [],
            }
            for flag in FLAG_NAMES:
                edge[flag] = bool(props.get(flag, False))
            edges.append(edge)
        cliffs: List[List[Tuple[float, float]]] = []
        cp = Path(cliffs_path) if cliffs_path else path.parent / "cliffs.geojson"
        if cp.exists() and cp.name != path.name:
            try:
                cd = json.loads(cp.read_text(encoding="utf-8"))
                for feat in cd.get("features", []):
                    g = feat.get("geometry") or {}
                    if g.get("type") == "LineString":
                        cliffs.append([(float(c[1]), float(c[0])) for c in g["coordinates"]])
            except Exception:
                cliffs = []
        return cls(edges, coords, cliffs)

    def has_node(self, node: str) -> bool:
        return node in self.coords or node in self.adj

    def search(self, src: str) -> Dict[str, Tuple[float, Tuple[str, ...], List[Dict[str, Any]]]]:
        """Dijkstra by length; ties broken by lexicographically smallest edge-ID sequence."""
        best: Dict[str, Tuple[float, Tuple[str, ...]]] = {src: (0.0, ())}
        paths: Dict[str, List[Dict[str, Any]]] = {src: []}
        pq: List[Tuple[float, Tuple[str, ...], str]] = [(0.0, (), src)]
        done = set()
        while pq:
            d, seq, u = heapq.heappop(pq)
            if u in done:
                continue
            done.add(u)
            for e in self.adj.get(u, []):
                v = e["to"]
                nd = round(d + e["km"], 9)
                nseq = seq + (e["id"],)
                if v not in best or (nd, nseq) < best[v]:
                    best[v] = (nd, nseq)
                    paths[v] = paths[u] + [e]
                    heapq.heappush(pq, (nd, nseq, v))
        return {n: (best[n][0], best[n][1], paths[n]) for n in best}

    def shortest_path(self, a: str, b: str) -> Optional[List[Dict[str, Any]]]:
        if a == b:
            return []
        res = self.search(a)
        return res[b][2] if b in res else None

    def safer_path(
        self,
        a: str,
        b: str,
        *,
        avoid_sor: bool = False,
        avoid_4wd: bool = False,
        avoid_single_offroad: bool = False,
    ) -> Optional[List[Dict[str, Any]]]:
        """Find a path minimizing hazard penalties first and actual distance second."""
        if a == b:
            return []

        def penalty(e: Dict[str, Any]) -> float:
            p = 0.0
            if avoid_sor and e.get("sor"):
                p += 10000.0
            if avoid_4wd and e.get("requires_4wd"):
                p += 10000.0
            if avoid_single_offroad and e.get("offroad") and e.get("no_coverage"):
                p += 10000.0
            return p

        best: Dict[str, Tuple[float, Tuple[str, ...]]] = {a: (0.0, ())}
        paths: Dict[str, List[Dict[str, Any]]] = {a: []}
        pq: List[Tuple[float, Tuple[str, ...], str]] = [(0.0, (), a)]
        done = set()
        while pq:
            cost, seq, u = heapq.heappop(pq)
            if u == b:
                return paths[b]
            if u in done:
                continue
            done.add(u)
            for e in self.adj.get(u, []):
                v = e["to"]
                nc = round(cost + penalty(e) + e["km"], 9)
                nseq = seq + (e["id"],)
                if v not in best or (nc, nseq) < best[v]:
                    best[v] = (nc, nseq)
                    paths[v] = paths[u] + [e]
                    heapq.heappush(pq, (nc, nseq, v))
        return None

    def cliff_distance_m(self, lat: float, lon: float) -> Optional[float]:
        if not self.cliffs:
            return None
        return min(point_to_polyline_m(lat, lon, line) for line in self.cliffs)
