"""Trip risk assessment: all numbers come from code (never from an LLM). Rules follow the track brief, sections 4.1-4.7."""

from __future__ import annotations

import csv
import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from safetrip.geo import Graph
from safetrip.kb import DATA_DIR, KnowledgeBase
from safetrip.sun import TZ_LOCAL, night_windows_around

LANGS = ("ru", "kk", "en")
RED_CODES = {"fuel_gap", "sor_wet", "vehicle_mismatch"}
SETTLEMENT_TYPES = {"settlement", "village", "town", "overnight", "camp"}

SUMMARY: Dict[str, Dict[str, str]] = {
    "fuel_gap": {
        "ru": "Доступно {available_range_km} км хода, а участок {segment} без заправки — {distance_km} км (больше 80% запаса).",
        "kk": "{available_range_km} км жүріс қоры бар, ал {segment} учаскесінде жанармай құйылмайтын {distance_km} км (қордың 80%-нан көп).",
        "en": "The {distance_km} km stretch {segment} exceeds 80% of the available {available_range_km} km range.",
    },
    "no_coverage_long": {
        "ru": "Участок {segment} без связи: {no_coverage_km} км, {drive_min} мин в пути.",
        "kk": "{segment} учаскесінде байланыс жоқ: {no_coverage_km} км, жолда {drive_min} мин.",
        "en": "No mobile coverage on {segment}: {no_coverage_km} km, {drive_min} min of driving.",
    },
    "sor_wet": {
        "ru": "Участок {segment} идёт по солончаку, осадки за 72 ч — {rain_72h_mm} мм (порог 5 мм).",
        "kk": "{segment} учаскесі сормен өтеді, 72 сағаттағы жауын-шашын — {rain_72h_mm} мм (шегі 5 мм).",
        "en": "Segment {segment} crosses a salt flat; rain over 72 h is {rain_72h_mm} mm (threshold 5 mm).",
    },
    "after_sunset": {
        "ru": "Прибытие в {segment} в {arrival}, после заката ({sunset}).",
        "kk": "{segment} нүктесіне {arrival} жетесіз, бұл күн батқаннан кейін ({sunset}).",
        "en": "Arrival at {segment} is at {arrival}, after sunset ({sunset}).",
    },
    "heat_water": {
        "ru": "Жара {temp_c} °C и воды {water_l_per_person_day} л на человека в сутки (нужно не меньше 5 л).",
        "kk": "Ыстық {temp_c} °C, адамға тәулігіне {water_l_per_person_day} л су (кемінде 5 л қажет).",
        "en": "Heat of {temp_c} °C and only {water_l_per_person_day} L of water per person per day (5 L needed).",
    },
    "single_vehicle_offroad": {
        "ru": "Одна машина на бездорожье без связи ({segment}).",
        "kk": "Байланыссыз жолсыз жерде жалғыз көлік ({segment}).",
        "en": "A single vehicle on off-road without coverage ({segment}).",
    },
    "vehicle_mismatch": {
        "ru": "На участке {segment} нужен полный привод, а у машины его нет.",
        "kk": "{segment} учаскесінде толық жетек қажет, көлікте жоқ.",
        "en": "Segment {segment} requires 4WD, the vehicle has none.",
    },
    "long_drive": {
        "ru": "За рулём {drive_min} мин за день {day} (больше 480 мин).",
        "kk": "{day}-күні рөлде {drive_min} мин (480 мин-ден көп).",
        "en": "{drive_min} min of driving on day {day} (over 480 min).",
    },
    "wind_dust": {
        "ru": "Порывы ветра {gust_m_s} м/с на открытом участке {segment} (порог 15 м/с).",
        "kk": "{segment} ашық учаскесінде жел екпіні {gust_m_s} м/с (шегі 15 м/с).",
        "en": "Wind gusts of {gust_m_s} m/s on open segment {segment} (threshold 15 m/s).",
    },
    "cliff_camp": {
        "ru": "Стоянка {segment} в {cliff_dist_m} м от обрыва (нужно не меньше 30 м).",
        "kk": "{segment} аялдамасы жарқабақтан {cliff_dist_m} м қашықтықта (кемінде 30 м қажет).",
        "en": "Camp {segment} is {cliff_dist_m} m from the cliff edge (30 m minimum).",
    },
    "permit_required": {
        "ru": "Участок {segment} входит в зону, где нужен пропуск.",
        "kk": "{segment} учаскесі рұқсатнама қажет аймаққа кіреді.",
        "en": "Segment {segment} is inside a permit-only zone.",
    },
    "sacred_site_rules": {
        "ru": "В маршруте сакральный объект {segment}: соблюдайте правила посещения.",
        "kk": "Бағытта киелі орын бар ({segment}): бару ережелерін сақтаңыз.",
        "en": "The route includes the sacred site {segment}: follow its visiting rules.",
    },
}

DISCLAIMER = {
    "ru": "Фактическая обстановка на маршруте может отличаться от данных пакета.",
    "kk": "Бағыттағы нақты жағдай пакет деректерінен өзгеше болуы мүмкін.",
    "en": "Real conditions on the route may differ from the data in this package.",
}


class Mitigations:
    def __init__(self, rows: List[Dict[str, str]]) -> None:
        self.rows = rows

    @classmethod
    def load(cls, path: Optional[str | Path] = None) -> "Mitigations":
        path = Path(path) if path else DATA_DIR / "mitigations.csv"
        with open(path, encoding="utf-8", newline="") as fh:
            return cls(list(csv.DictReader(fh)))

    def for_factor(self, code: str, first_interval: bool = False) -> List[Dict[str, str]]:
        out = []
        for r in self.rows:
            if r["factor"] != code:
                continue
            cond = (r.get("condition") or "").strip()
            if cond == "first_interval" and not first_interval:
                continue
            if cond == "later_interval" and first_interval:
                continue
            out.append(r)
        return out


def _parse_dt(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=TZ_LOCAL)


def _fmt(n: float) -> float:
    return round(n + 1e-9, 1)


def _insufficient(trip_id: str, missing: List[str]) -> Dict[str, Any]:
    names = ", ".join(missing)
    return {
        "trip_id": trip_id,
        "status": "insufficient_data",
        "risk": None,
        "missing": missing,
        "factors": [],
        "mitigations": [],
        "segments": [],
        "summary_ru": f"Недостаточно данных: не хватает {names}. Уровень риска не присвоен.",
        "summary_kk": f"Деректер жеткіліксіз: {names} жоқ. Тәуекел деңгейі берілмеді.",
        "summary_en": f"Insufficient data: missing {names}. No risk level assigned.",
    }


def assess_trip(
    trip: Dict[str, Any],
    graph: Graph,
    kb: Optional[KnowledgeBase] = None,
    mits: Optional[Mitigations] = None,
    *,
    _compute_alt: bool = True,
) -> Dict[str, Any]:
    kb = kb or KnowledgeBase.load()
    mits = mits or Mitigations.load()
    tid = str(trip.get("trip_id", "?"))
    missing: List[str] = []

    days = trip.get("days") or []
    if not days:
        return _insufficient(tid, ["days"])
    veh = trip.get("vehicle") or {}
    for f in ("drive", "full_range_km", "fuel_fraction"):
        if veh.get(f) is None:
            missing.append(f"vehicle.{f}")
    for f in ("vehicles", "people", "water_l"):
        if trip.get(f) is None:
            missing.append(f)
    for i, d in enumerate(days, 1):
        if not d.get("nodes"):
            missing.append(f"days[{i}].nodes")
        if not d.get("start_at"):
            missing.append(f"days[{i}].start_at")
    if missing:
        return _insufficient(tid, missing)

    weather = trip.get("weather") or {}
    miss: Set[str] = set()

    def wx(field: str, day: int, edge_id: Optional[str] = None) -> Optional[float]:
        for src in (
            (weather.get("by_edge") or {}).get(edge_id) if edge_id else None,
            (weather.get("by_day") or {}).get(str(day)),
            weather,
        ):
            if isinstance(src, dict) and src.get(field) is not None:
                return float(src[field])
        miss.add(f"weather.{field}")
        return None

    drive_type = str(veh["drive"]).upper()
    has_4wd = drive_type in ("4WD", "AWD", "4X4")
    full_range = float(veh["full_range_km"])
    fuel_fraction = float(veh["fuel_fraction"])
    vehicles = int(trip["vehicles"])
    people = max(1, int(trip["people"]))
    water_l = float(trip["water_l"])
    n_days = len(days)
    fuel_avail: Set[str] = set(trip.get("fuel_available") or [])
    permit_zones: Set[str] = set(trip.get("permit_zones") or [])
    sacred_nodes: Set[str] = set(trip.get("sacred_points") or [])
    node_types: Dict[str, str] = trip.get("node_types") or {}

    # ---- routing ----
    legs: List[Dict[str, Any]] = []  # one per consecutive required node pair
    for di, d in enumerate(days, 1):
        nodes = d["nodes"]
        for a, b in zip(nodes, nodes[1:]):
            for n in (a, b):
                if not graph.has_node(n):
                    missing.append(f"graph node {n}")
            if missing:
                continue
            path = graph.shortest_path(a, b)
            if path is None:
                missing.append(f"route {a}->{b} in graph")
                continue
            legs.append({"day": di, "from": a, "to": b, "edges": path})
    if missing:
        return _insufficient(tid, sorted(set(missing)))
    if not legs:
        return _insufficient(tid, ["route (at least two nodes in a day)"])

    factors: List[Dict[str, Any]] = []
    seen: Set[Tuple[str, str, int]] = set()

    def add(code: str, segment: str, day: int, evidence: Dict[str, Any], **private: Any) -> None:
        key = (code, segment, day)
        if key in seen:
            return
        seen.add(key)
        f = {"code": code, "segment": segment, "day": day, "evidence": evidence}
        f.update({f"_{k}": v for k, v in private.items()})
        factors.append(f)

    # ---- timeline, per-edge factors, fuel and coverage intervals ----
    arrivals: List[Dict[str, Any]] = []  # required-node arrivals with node, day, time
    day_drive: Dict[int, float] = {}
    segments_out: List[Dict[str, Any]] = []

    interval_start = days[0]["nodes"][0]
    interval_km = 0.0
    interval_range = full_range * fuel_fraction
    first_interval = True
    cov_edges: List[Dict[str, Any]] = []
    cov_day = 1

    def close_cov(day: int) -> None:
        nonlocal cov_edges
        if cov_edges:
            km = sum(e["km"] for e in cov_edges)
            mins = sum(e["minutes"] for e in cov_edges)
            if km > 100.0 or mins > 120.0:
                seg = cov_edges[0]["id"] if len(cov_edges) == 1 else f"{cov_edges[0]['id']}..{cov_edges[-1]['id']}"
                add("no_coverage_long", seg, day, {"no_coverage_km": _fmt(km), "drive_min": round(mins)})
        cov_edges = []

    def close_fuel(end_node: str, day: int) -> None:
        nonlocal interval_start, interval_km, interval_range, first_interval
        if interval_km > 0 and interval_km * 5 > interval_range * 4:  # km > 80% of range, exact arithmetic
            add(
                "fuel_gap",
                f"{interval_start}-{end_node}",
                day,
                {"distance_km": _fmt(interval_km), "available_range_km": _fmt(interval_range)},
                first=first_interval,
            )
        interval_start, interval_km, first_interval = end_node, 0.0, False

    current_day = 0
    clock: Optional[datetime] = None
    stops_by_day: Dict[int, Dict[str, float]] = {}
    for di, d in enumerate(days, 1):
        stops_by_day[di] = {}
        for s in d.get("stops") or []:
            stops_by_day[di][s["node"]] = stops_by_day[di].get(s["node"], 0.0) + float(s.get("minutes", 0))

    route_nodes_by_day: Dict[int, List[str]] = {}
    for leg in legs:
        day = leg["day"]
        if day != current_day:
            current_day = day
            clock = _parse_dt(days[day - 1]["start_at"])
            first_node = days[day - 1]["nodes"][0]
            arrivals.append({"day": day, "node": first_node, "at": clock, "is_start": True})
            route_nodes_by_day.setdefault(day, []).append(first_node)
        leg_km = 0.0
        leg_min = 0.0
        for e in leg["edges"]:
            km, mins = e["km"], e["minutes"]
            leg_km += km
            leg_min += mins
            day_drive[day] = day_drive.get(day, 0.0) + mins
            seg = e["id"]
            if e["requires_4wd"] and not has_4wd:
                add("vehicle_mismatch", seg, day, {"drive": drive_type, "requires_4wd": True})
            if e["sor"]:
                rain = wx("rain_72h_mm", day, seg)
                if rain is not None and rain > 5.0:
                    add("sor_wet", seg, day, {"rain_72h_mm": rain})
            if e["offroad"] and e["no_coverage"] and vehicles == 1:
                add("single_vehicle_offroad", seg, day, {"vehicles": vehicles})
            if e["open_terrain"]:
                gust = wx("gust_m_s", day, seg)
                if gust is not None and gust > 15.0:
                    add("wind_dust", seg, day, {"gust_m_s": gust})
            if e["restricted"] or seg in permit_zones or e["to"] in permit_zones:
                add("permit_required", seg, day, {"zone": "restricted" if e["restricted"] else "listed"})
            if e["no_coverage"]:
                cov_edges.append(e)
                cov_day = day
            else:
                close_cov(cov_day)
            interval_km += km
            if e["to"] in fuel_avail:
                close_fuel(e["to"], day)
                interval_range = full_range
            route_nodes_by_day.setdefault(day, []).append(e["to"])
        clock = clock + timedelta(minutes=leg_min)
        arrivals.append({"day": day, "node": leg["to"], "at": clock, "is_start": False})
        segments_out.append(
            {"id": f"{leg['from']}-{leg['to']}", "day": day, "distance_km": _fmt(leg_km), "drive_min": round(leg_min)}
        )
        clock = clock + timedelta(minutes=stops_by_day[day].get(leg["to"], 0.0))
    close_cov(cov_day)
    last_day = legs[-1]["day"]
    close_fuel(legs[-1]["to"], last_day)

    # ---- long_drive ----
    for day, mins in day_drive.items():
        if mins > 480.0:
            add("long_drive", "day", day, {"drive_min": round(mins), "day": day})

    # ---- heat_water ----
    per_person_day = water_l / people / n_days
    for di in range(1, n_days + 1):
        if di not in day_drive:
            continue
        temp = wx("temp_c", di)
        if temp is not None and temp > 38.0 and per_person_day < 5.0:
            add("heat_water", "trip", di, {"temp_c": temp, "water_l_per_person_day": round(per_person_day, 2)})

    # ---- after_sunset ----
    first_arrival_of_node: Dict[Tuple[int, str], Dict[str, Any]] = {}
    for a in arrivals:
        if not a["is_start"]:
            first_arrival_of_node.setdefault((a["day"], a["node"]), a)
    for di, d in enumerate(days, 1):
        if di not in day_drive:
            continue
        last_node = [a for a in arrivals if a["day"] == di][-1]["node"]
        for (day, node), a in first_arrival_of_node.items():
            if day != di:
                continue
            checked = node == last_node or node_types.get(node) in SETTLEMENT_TYPES
            if not checked:
                continue
            at = a["at"]
            windows: List[Tuple[datetime, datetime]] = []
            given = [w for w in (d.get("night_windows") or []) if w.get("node") in (None, node)]
            if given:
                windows = [(_parse_dt(w["sunset_at"]), _parse_dt(w["next_sunrise_at"])) for w in given]
            else:
                c = graph.coords.get(node) or kb.coords(node)
                if c is None:
                    miss.add(f"night_windows or coordinates for node {node}")
                    continue
                windows = night_windows_around(at, c[0], c[1])
            for ss, sr in windows:
                if ss < at < sr:  # strictly inside the open interval
                    add(
                        "after_sunset", node, di,
                        {"arrival": at.strftime("%H:%M"), "sunset": ss.strftime("%H:%M")},
                    )
                    break

    # ---- cliff_camp ----
    for di, d in enumerate(days, 1):
        for camp in d.get("camps") or []:
            dist = camp.get("cliff_dist_m")
            if dist is None and camp.get("lat") is not None and camp.get("lon") is not None:
                dist = graph.cliff_distance_m(float(camp["lat"]), float(camp["lon"]))
            cid = str(camp.get("id") or camp.get("node") or "camp")
            if dist is None:
                miss.add(f"cliff distance for camp {cid}")
                continue
            if float(dist) < 30.0:
                add("cliff_camp", cid, di, {"cliff_dist_m": round(float(dist), 1)})

    # ---- sacred_site_rules ----
    for di, nodes in route_nodes_by_day.items():
        for n in nodes:
            if n in sacred_nodes or kb.is_sacred(n):
                add("sacred_site_rules", n, di, {"place": n})

    if miss:
        return _insufficient(tid, sorted(miss))

    # ---- level (section 4.6) ----
    codes = {f["code"] for f in factors}
    if codes & RED_CODES or {"no_coverage_long", "single_vehicle_offroad"} <= codes:
        risk = "red"
    elif codes - {"sacred_site_rules"}:
        risk = "yellow"
    else:
        risk = "green"

    # ---- mitigations (deduplicated per (code, param)) ----
    mitigations: List[Dict[str, Any]] = []
    seen_m: Set[Tuple[str, Any]] = set()
    for f in factors:
        for row in mits.for_factor(f["code"], first_interval=bool(f.get("_first"))):
            param: Any = None
            if f["code"] == "heat_water":
                param = max(1, math.ceil(5.0 * people * n_days - water_l - 1e-9))
            elif f["code"] == "cliff_camp":
                param = 30
            elif f["code"] == "sacred_site_rules":
                param = f["segment"]
            key = (row["code"], param)
            if key in seen_m:
                continue
            seen_m.add(key)
            item: Dict[str, Any] = {
                "code": row["code"],
                "text": {lg: row[f"text_{lg}"] for lg in LANGS},
            }
            if param is not None:
                item["param"] = param
            mitigations.append(item)

    for f in factors:
        for k in [k for k in f if k.startswith("_")]:
            del f[k]

    # ---- summaries ----
    def factor_text(f: Dict[str, Any], lang: str) -> str:
        tpl = SUMMARY[f["code"]][lang]
        seg = f["segment"]
        shown = kb.name(seg, lang) if seg in kb.by_id else seg  # human place name instead of a node ID
        ctx = {**f["evidence"], "segment": shown, "day": f["day"]}
        try:
            return tpl.format(**ctx)
        except KeyError:
            return tpl

    for f in factors:
        f["text"] = {lg: factor_text(f, lg) for lg in LANGS}

    def build_summary(lang: str) -> str:
        parts = [f["text"][lang] for f in factors]
        if not parts:
            parts.append({"ru": "Факторов риска не выявлено.", "kk": "Тәуекел факторлары анықталмады.",
                          "en": "No risk factors found."}[lang])
        parts.extend(m["text"][lang] for m in mitigations)
        return " ".join(parts)

    out: Dict[str, Any] = {
        "trip_id": tid,
        "status": "ok",
        "risk": risk,
        "segments": segments_out,
        "factors": factors,
        "mitigations": mitigations,
        "arrivals": [
            {"day": a["day"], "node": a["node"], "at": a["at"].isoformat(timespec="minutes")}
            for a in arrivals if not a["is_start"]
        ],
        "edges": [
            {"id": e["id"], "from": e["from"], "to": e["to"], "km": _fmt(e["km"]), "surface": e["surface"],
             "no_coverage": e["no_coverage"], "offroad": e["offroad"], "path": e.get("path", [])}
            for leg in legs for e in leg["edges"]
        ],
        "summary_ru": build_summary("ru"),
        "summary_kk": build_summary("kk"),
        "summary_en": build_summary("en"),
        "disclaimer": DISCLAIMER,
    }

    if _compute_alt and risk in ("red", "yellow") and (codes & {"sor_wet", "vehicle_mismatch", "single_vehicle_offroad"}):
        alt_edges: List[Dict[str, Any]] = []
        alt_nodes: List[str] = [days[0]["nodes"][0]]
        for leg in legs:
            sp = graph.safer_path(
                leg["from"],
                leg["to"],
                avoid_sor=("sor_wet" in codes),
                avoid_4wd=("vehicle_mismatch" in codes),
                avoid_single_offroad=("single_vehicle_offroad" in codes),
            )
            if sp is None:
                alt_edges = []
                break
            alt_edges.extend(sp)
            for e in sp:
                alt_nodes.append(e["to"])
        orig_ids = [e["id"] for leg in legs for e in leg["edges"]]
        alt_ids = [e["id"] for e in alt_edges]
        if alt_edges and alt_ids != orig_ids:
            # Evaluate alternative path via full rules by passing explicit intermediate nodes
            alt_trip = {**trip, "days": [{"day": 1, "nodes": alt_nodes, "start_at": days[0]["start_at"], "stops": []}]}
            alt_res = assess_trip(alt_trip, graph, kb, mits, _compute_alt=False)
            rank = {"green": 0, "yellow": 1, "red": 2}
            orig_haz = sum(1 for f in factors if f["code"] in {"sor_wet", "vehicle_mismatch", "single_vehicle_offroad"})
            alt_haz = sum(1 for f in alt_res.get("factors", []) if f["code"] in {"sor_wet", "vehicle_mismatch", "single_vehicle_offroad"})
            if alt_res.get("status") == "ok" and (
                rank[alt_res["risk"]] < rank[risk] or alt_haz < orig_haz
            ):
                out["safe_alternative"] = {
                    "nodes": alt_nodes,
                    "edges": alt_res["edges"],
                    "distance_km": round(sum(e["km"] for e in alt_edges), 1),
                    "drive_min": round(sum(e["minutes"] for e in alt_edges)),
                    "risk": alt_res["risk"],
                }

    return out
