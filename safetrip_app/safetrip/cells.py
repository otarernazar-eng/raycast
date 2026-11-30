"""Search cells for a manually flown drone (pure Python, no dependencies).

The incident point is the *corner* shared by four cells (grid vertex at the origin); the landing point is
the same vertex. Cells whose centre lies inside the circle are kept, ranked by distance ring to the incident
(rings one cell wide, by angle inside a ring), then packed into batteries; inside a battery the flight order is a serpentine.

Every number below is an ASSUMPTION that has not been confirmed in the field (see ASSUMPTION).

Reference table from analysis/01_search_cells.md (centres inside the circle, "оценка"):
    R=100 m -> 16 cells / 2 batteries      R=150 m -> 44 / 4
    R=300 m -> 172 / ~17                   R=600 m -> 716 / 60-80
Cell counts reproduce exactly (same lattice: 16 / 44 / 172 / 716).  Battery counts here: 2 / 5 / 18 / 72.
They differ from the report (2 / 4 / ~17 / 60-80) only because the report flattened every cell to 70 s,
while here each battery is packed from real inter-cell distances, 60 s take-off/landing overhead and the
out/back flight from the landing point (it grows with the ring: ~10 cells per battery instead of 11 beyond
the first ring).  R=150 m is the one case outside the report's +-20 % (5 vs 4); the honest reading is
"4-5 batteries".  Far batteries relocate the landing point (relocate_mean_dist_m).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple, Union

ASSUMPTION = "допущение, полем не подтверждено"
M_PER_DEG_LAT = 111_320.0


def frame_on_ground(alt_m: float, fov_diag_deg: float, aspect: Tuple[int, int] = (4, 3)) -> Tuple[float, float]:
    """Camera looking straight down: (width, height) of the frame on the ground, metres."""
    diag = 2.0 * alt_m * math.tan(math.radians(fov_diag_deg / 2.0))
    k = math.hypot(*aspect)
    return round(diag * aspect[0] / k, 1), round(diag * aspect[1] / k, 1)


def _profile(**kw: Any) -> Dict[str, Any]:
    asp = kw.get("aspect", (4, 3))
    if "frame_m" in kw:                      # frame given explicitly (not derived from a diagonal angle)
        w, h = kw["frame_m"]
    else:
        w, h = frame_on_ground(kw["altitude_m"], kw["fov_diag_deg"], asp)
    kw["frame_m"] = [w, h]
    kw["aspect"] = "%d:%d" % asp
    kw["lane_overlap_pct"] = round(100.0 * (1.0 - kw["lane_m"] / w))
    kw["passes_per_cell"] = int(round(kw["cell_m"] / kw["lane_m"]))
    kw["status"] = ASSUMPTION
    return kw


PROFILES: Dict[str, Dict[str, Any]] = {
    # ESP32-CAM (OV2640) on the DJI Mini 2: 12 m, 65 deg diagonal (assumed), 4:3, camera straight down.
    "esp32cam": _profile(
        label="ESP32-CAM (OV2640), высота 12 м",
        altitude_m=12,
        fov_diag_deg=65,
        camera_pointing="nadir",
        lane_step_factor=0.675,        # lane step = 0.675 * frame width (34 % overlap)
        lane_m=8,                      # 0.675 * 12.2 = 8.2 -> 8 m
        cell_m=40,                     # 5 passes x 8 m
        speed_m_s=5,
        turn_s=4,                      # per U-turn between passes
        battery_nominal_min=18,
        battery_budget_min=15,         # reserve ~17 %
        takeoff_landing_overhead_s=60,
        relocate_mean_dist_m=250,      # mean pack distance > this -> move the landing point
    ),
    # Main DJI camera, for the future: only parameters, same maths.
    "dji_main": _profile(
        label="DJI основная камера, высота 40 м",
        altitude_m=40,
        frame_m=[55.0, 31.0],          # ~55 x 31 m at 40 m (given, not derived)
        aspect=(16, 9),
        camera_pointing="nadir",
        lane_step_factor=0.675,
        lane_m=37.5,
        cell_m=150,                    # 4 passes x 37.5 m
        speed_m_s=7,
        turn_s=4,
        battery_nominal_min=18,
        battery_budget_min=15,
        takeoff_landing_overhead_s=60,
        relocate_mean_dist_m=250,
    ),
}

ProfileLike = Union[str, Dict[str, Any]]


def get_profile(profile: ProfileLike) -> Dict[str, Any]:
    if isinstance(profile, dict):
        return profile
    if profile not in PROFILES:
        raise KeyError(profile)
    return PROFILES[profile]


# --------------------------------------------------------------------------- geometry helpers
def xy_to_latlon(lat0: float, lon0: float, x_m: float, y_m: float) -> List[float]:
    """East/north metres from (lat0, lon0) -> [lat, lon]."""
    lat = lat0 + y_m / M_PER_DEG_LAT
    lon = lon0 + x_m / (M_PER_DEG_LAT * max(1e-6, math.cos(math.radians(lat0))))
    return [round(lat, 6), round(lon, 6)]


def cell_time_s(p: Dict[str, Any]) -> float:
    """Time to fly one cell: n passes along the cell + (n-1) lane shifts, plus (n-1) turns."""
    n = int(p["passes_per_cell"])
    path = n * p["cell_m"] + (n - 1) * p["lane_m"]
    return path / p["speed_m_s"] + (n - 1) * p["turn_s"]


# --------------------------------------------------------------------------- cells
def make_cells(lat: float, lon: float, radius_m: float, profile: ProfileLike = "esp32cam") -> List[Dict[str, Any]]:
    """Cells whose centre is within radius_m of (lat, lon), ranked by distance (1 = closest).

    Returned dicts carry id ("C01"...), center [lat, lon], size_m, bounds [[s, w], [n, e]], rank, dist_m
    and the internal lattice position xy (metres from the incident) / ij (grid index).
    """
    p = get_profile(profile)
    s = float(p["cell_m"])
    half = s / 2.0
    n = int(math.ceil(radius_m / s)) + 1
    found: List[Tuple[float, float, int, int, float, float]] = []
    for i in range(-n, n):
        for j in range(-n, n):
            cx, cy = (i + 0.5) * s, (j + 0.5) * s
            d = math.hypot(cx, cy)
            if d <= radius_m:
                ang = math.atan2(cy, cx) % (2 * math.pi)
                found.append((round(d, 6), ang, i, j, cx, cy))
    # rank = distance ring (one cell wide), inside a ring by angle: a battery then gets a compact arc/blob,
    # not 8 symmetric cells scattered over all four directions (which would make every transfer huge).
    found.sort(key=lambda t: (int(t[0] // s), t[1]))
    width = max(2, len(str(len(found))))
    cells: List[Dict[str, Any]] = []
    for rank, (d, _ang, i, j, cx, cy) in enumerate(found, start=1):
        south_west = xy_to_latlon(lat, lon, cx - half, cy - half)
        north_east = xy_to_latlon(lat, lon, cx + half, cy + half)
        cells.append({
            "id": f"C{rank:0{width}d}",
            "center": xy_to_latlon(lat, lon, cx, cy),
            "size_m": int(s) if float(s).is_integer() else s,
            "bounds": [south_west, north_east],
            "rank": rank,
            "dist_m": round(d, 1),
            "xy": [cx, cy],
            "ij": [i, j],
        })
    return cells


def _snake(cells: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: Dict[int, List[Dict[str, Any]]] = {}
    for c in cells:
        rows.setdefault(c["ij"][1], []).append(c)
    out: List[Dict[str, Any]] = []
    for k, j in enumerate(sorted(rows)):
        row = sorted(rows[j], key=lambda c: c["ij"][0], reverse=bool(k % 2))
        out.extend(row)
    return out


def _pack_stats(cells: Sequence[Dict[str, Any]], p: Dict[str, Any]) -> Dict[str, Any]:
    order = _snake(cells)
    v = p["speed_m_s"]
    mean_d = sum(c["dist_m"] for c in cells) / len(cells)
    relocate = mean_d > p["relocate_mean_dist_m"]
    if relocate:
        home = (sum(c["xy"][0] for c in cells) / len(cells), sum(c["xy"][1] for c in cells) / len(cells))
    else:
        home = (0.0, 0.0)
    t = p["takeoff_landing_overhead_s"] + len(order) * cell_time_s(p)
    for a, b in zip(order, order[1:]):
        t += math.hypot(a["xy"][0] - b["xy"][0], a["xy"][1] - b["xy"][1]) / v
    t += math.hypot(order[0]["xy"][0] - home[0], order[0]["xy"][1] - home[1]) / v
    t += math.hypot(order[-1]["xy"][0] - home[0], order[-1]["xy"][1] - home[1]) / v
    return {"order": order, "time_s": t, "mean_dist_m": mean_d, "relocate": relocate, "home": home}


def pack_batteries(cells: List[Dict[str, Any]], profile: ProfileLike = "esp32cam") -> List[Dict[str, Any]]:
    """Greedy packing of rank-ordered cells into batteries (time budget from the profile).

    Annotates every cell in place with `battery` (1-based) and `order` (1-based flight order over the whole
    mission: battery by battery, serpentine inside a battery). Returns one dict per battery:
    {n, cells: [ids in flight order], time_s, mean_dist_m, relocate_landing, landing_xy_m}.
    """
    p = get_profile(profile)
    budget = p["battery_budget_min"] * 60.0
    groups: List[List[Dict[str, Any]]] = []
    cur: List[Dict[str, Any]] = []
    for c in cells:
        trial = cur + [c]
        if cur and _pack_stats(trial, p)["time_s"] > budget:
            groups.append(cur)
            cur = [c]
        else:
            cur = trial
    if cur:
        groups.append(cur)

    batteries: List[Dict[str, Any]] = []
    order_no = 0
    for n, g in enumerate(groups, start=1):
        st = _pack_stats(g, p)
        for c in st["order"]:
            order_no += 1
            c["battery"] = n
            c["order"] = order_no
        batteries.append({
            "n": n,
            "cells": [c["id"] for c in st["order"]],
            "time_s": round(st["time_s"]),
            "mean_dist_m": round(st["mean_dist_m"], 1),
            "relocate_landing": bool(st["relocate"]),
            "landing_xy_m": [round(st["home"][0], 1), round(st["home"][1], 1)],
        })
    return batteries


def equivalent_covered_radius_m(n_cells: int, p: Dict[str, Any], cap_m: float) -> int:
    """Radius of a circle that one pack of n cells covers 'about fully' (ESTIMATE).

    Area-equivalent radius sqrt(n * cell^2 / pi) times 0.8: a union of squares is not a disc, and the cells
    on the rim are only partly useful.  For 11 cells of 40 m this gives 60 m (report 01: "1 battery ~ 60 m").
    """
    r = 0.8 * math.sqrt(n_cells * p["cell_m"] ** 2 / math.pi)
    return int(round(min(r, cap_m)))
