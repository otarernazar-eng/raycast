"""Generates every data file of the package (kb, graphs, layers, mitigations, trips, questions, labels, schemas).

Run:  python tools/build_data.py
Validation labels are produced from the *rules of the brief* (thresholds written here independently of the engine).
"""

from __future__ import annotations

import csv
import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mangystau_catalog import ALL_PLACES  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
TZ = timezone(timedelta(hours=5))
DATE = "2026-11-30"
PLACES = ALL_PLACES


def wjson(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def wjsonl(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------- knowledge base
def build_kb():
    rows = []
    for p in PLACES:
        fields = {"description": p["desc"]}
        if p.get("rules"):
            fields["rules"] = p["rules"]
        if p.get("hours"):
            fields["hours"] = p["hours"]
        if p.get("phone"):
            fields["phone"] = p["phone"]
        rows.append({
            "id": p["id"],
            "type": p["type"],
            "names": p["names"],
            "aliases": p.get("aliases", []),
            "coordinates": [p["lon"], p["lat"]],
            "services": {
                "fuel": bool(p.get("fuel")),
                "water": bool(p.get("water")),
                "medical": bool(p.get("medical")),
                "rescue": bool(p.get("rescue")),
            },
            "fields": fields,
            "source": p["source"],
            "source_date": DATE,
            "verified": False,
            "notes": "Coordinates approximate; kk/en texts are machine translations pending human review.",
        })
    wjsonl(DATA / "kb" / "places.jsonl", rows)


# --------------------------------------------------------------------------- graphs
def feature(eid, u, v, km, surface, coords_lonlat, **flags):
    props = {"id": eid, "from": u, "to": v, "length_km": km, "surface": surface}
    for k in ("offroad", "requires_4wd", "no_coverage", "sor", "open_terrain", "restricted"):
        props[k] = bool(flags.get(k, False))
    return {"type": "Feature", "properties": props,
            "geometry": {"type": "LineString", "coordinates": coords_lonlat}}


def _curved_lonlat(eid, p1, p2, n=10):
    import math as _m
    la1, lo1 = p1
    la2, lo2 = p2
    dx, dy = lo2 - lo1, la2 - la1
    dist = _m.hypot(dx, dy) or 1e-6
    nx, ny = -dy / dist, dx / dist
    amp = min(0.05, dist * 0.08) * (1.0 if sum(ord(c) for c in eid) % 2 == 0 else -1.0)
    pts = []
    for i in range(n + 1):
        t = i / n
        w = _m.sin(_m.pi * t) * amp
        pts.append([round(lo1 + dx * t + nx * w, 5), round(la1 + dy * t + ny * w, 5)])
    pts[0] = [round(lo1, 5), round(la1, 5)]
    pts[-1] = [round(lo2, 5), round(la2, 5)]
    return pts


def build_roads():
    c = {p["id"]: (p["lat"], p["lon"]) for p in PLACES}
    raw = [
        # Core 9 edges (exact distances & flags preserved for T-001 / QA / routing invariants)
        ("E01", "aktau", "shetpe", 105.0, "asphalt", dict(open_terrain=True)),
        ("E02", "aktau", "zhanaozen", 150.0, "asphalt", dict(open_terrain=True)),
        ("E03", "aktau", "shakpak_ata", 130.0, "grader", dict(no_coverage=True, open_terrain=True)),
        ("E04", "shetpe", "tuzbair", 125.0, "dirt", dict(requires_4wd=True, no_coverage=True, sor=True, open_terrain=True)),
        ("E05", "zhanaozen", "shopan_ata", 65.0, "asphalt", dict(open_terrain=True)),
        ("E06", "shopan_ata", "beket_ata", 95.0, "grader", dict(no_coverage=True, open_terrain=True)),
        ("E07", "shopan_ata", "bozzhyra", 85.0, "offroad", dict(offroad=True, requires_4wd=True, no_coverage=True, sor=True, open_terrain=True)),
        ("E08", "bozzhyra", "beket_ata", 42.0, "offroad", dict(offroad=True, requires_4wd=True, no_coverage=True, open_terrain=True)),
        ("E09", "tuzbair", "shopan_ata", 115.0, "offroad", dict(offroad=True, requires_4wd=True, no_coverage=True, sor=True, open_terrain=True)),

        # Safer non-sor grader detour around E07 (longer: 48+75=123 km > 85 km, so normal shortest stays 300 km)
        ("E10", "shopan_ata", "senek", 48.0, "grader", dict(no_coverage=False, open_terrain=True)),
        ("E11", "senek", "bozzhyra", 75.0, "grader", dict(no_coverage=True, open_terrain=True)),

        # Northern & plateau corridor (non-sor detour Shetpe -> Zharmysh -> Sai-Utes -> Shopan-Ata = 245 km)
        ("E12", "shetpe", "zharmysh", 35.0, "asphalt", dict(open_terrain=True)),
        ("E13", "zharmysh", "sai_utes", 115.0, "grader", dict(open_terrain=True)),
        ("E14", "sai_utes", "shopan_ata", 95.0, "grader", dict(no_coverage=True, open_terrain=True)),
        ("E15", "sai_utes", "beineu", 165.0, "asphalt", dict(open_terrain=True)),
        ("E16", "beineu", "borankul", 78.0, "asphalt", dict(open_terrain=True)),
        ("E17", "beineu", "beket_ata_beineu", 16.0, "dirt", dict(no_coverage=True, open_terrain=True)),
        ("E18", "beineu", "sisem_ata", 138.0, "grader", dict(no_coverage=True, open_terrain=True)),
        ("E19", "beineu", "akzhigit", 40.0, "asphalt", dict(open_terrain=True)),

        # Highway stops & coastal / Tupkaragan loop
        ("E20", "aktau", "zhetybai", 75.0, "asphalt", dict(open_terrain=True)),
        ("E21", "zhetybai", "zhanaozen", 80.0, "asphalt", dict(open_terrain=True)),
        ("E22", "aktau", "kuryk", 68.0, "asphalt", dict(open_terrain=True)),
        ("E23", "kuryk", "kendirli", 135.0, "asphalt", dict(open_terrain=True)),
        ("E24", "aktau", "akshukur", 18.0, "asphalt", dict(open_terrain=True)),
        ("E25", "akshukur", "saura", 45.0, "grader", dict(open_terrain=True)),
        ("E26", "saura", "fort_shevchenko", 62.0, "asphalt", dict(open_terrain=True)),
        ("E27", "fort_shevchenko", "bautino", 6.0, "asphalt", dict(open_terrain=False)),
        ("E28", "fort_shevchenko", "sultan_epe", 65.0, "grader", dict(no_coverage=True, open_terrain=True)),
        ("E29", "sultan_epe", "shakpak_ata", 22.0, "dirt", dict(no_coverage=True, open_terrain=True)),
        ("E30", "shakpak_ata", "taushyk", 28.0, "grader", dict(open_terrain=True)),
        ("E31", "taushyk", "torysh", 26.0, "dirt", dict(no_coverage=True, open_terrain=True)),
        ("E32", "shetpe", "sherkala", 18.0, "grader", dict(open_terrain=True)),
        ("E33", "sherkala", "airakty", 16.0, "dirt", dict(requires_4wd=False, open_terrain=True)),
        ("E34", "airakty", "torysh", 48.0, "dirt", dict(no_coverage=True, open_terrain=True)),
        ("E35", "shetpe", "otpan_tau", 24.0, "asphalt", dict(open_terrain=True)),
        ("E36", "otpan_tau", "mangystau_v", 65.0, "asphalt", dict(open_terrain=True)),
        ("E37", "mangystau_v", "aktau", 20.0, "asphalt", dict(open_terrain=False)),
        ("E38", "bozzhyra", "bokty", 22.0, "dirt", dict(requires_4wd=True, no_coverage=True, sor=True, open_terrain=True)),
        ("E39", "bokty", "kyzylkup", 20.0, "dirt", dict(requires_4wd=True, no_coverage=True, open_terrain=True)),
        ("E40", "bozzhyra", "bozzhyra_fangs", 12.0, "offroad", dict(offroad=True, requires_4wd=True, no_coverage=True, open_terrain=True)),
        ("E41", "bozzhyra", "karynzharyk", 92.0, "offroad", dict(offroad=True, requires_4wd=True, no_coverage=True, sor=True, open_terrain=True)),
        ("E42", "beket_ata", "kaplankyr", 110.0, "offroad", dict(offroad=True, requires_4wd=True, no_coverage=True, open_terrain=True, restricted=True)),
        ("E43", "aktau", "dchs_aktau", 2.0, "asphalt", dict(open_terrain=False)),
        ("E44", "zhetybai", "karaman_ata", 44.0, "dirt", dict(no_coverage=True, open_terrain=True)),
        ("E45", "sherkala", "masat_ata", 95.0, "dirt", dict(no_coverage=True, open_terrain=True)),
    ]
    cache_path = DATA / "geo" / "road_paths_cache.json"
    road_cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    feats = []
    for eid, u, v, km, s, fl in raw:
        pts_lonlat = road_cache.get(eid) or _curved_lonlat(eid, c[u], c[v])
        feats.append(feature(eid, u, v, km, s, pts_lonlat, **fl))
        feats.append(feature(eid + "R", v, u, km, s, list(reversed(pts_lonlat)), **fl))
    wjson(DATA / "geo" / "roads.geojson", {"type": "FeatureCollection", "features": feats})

    def poly(box):
        (la1, lo1), (la2, lo2) = box
        return {"type": "Polygon", "coordinates": [[[lo1, la1], [lo2, la1], [lo2, la2], [lo1, la2], [lo1, la1]]]}

    wjson(DATA / "geo" / "sor.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": "Tuzbair sor (approx.)"}, "geometry": poly(((43.85, 52.9), (44.15, 53.5)))},
        {"type": "Feature", "properties": {"name": "Bozzhyra / Bokty sor (approx.)"}, "geometry": poly(((43.35, 53.85), (43.52, 54.15)))},
        {"type": "Feature", "properties": {"name": "Kaidak sor (approx.)"}, "geometry": poly(((44.75, 53.20), (45.25, 53.95)))},
    ]})
    wjson(DATA / "geo" / "coverage.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": "Ustyurt / Oglandy no coverage (approx.)"}, "geometry": poly(((43.2, 53.4), (44.1, 54.5)))},
        {"type": "Feature", "properties": {"name": "Tupkaragan north no coverage (approx.)"}, "geometry": poly(((44.35, 50.85), (44.65, 51.35)))},
    ]})
    wjson(DATA / "geo" / "restricted.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": "Ustyurt State Nature Reserve (permit required)"}, "geometry": poly(((42.55, 54.10), (43.05, 54.75)))},
    ]})
    wjson(DATA / "geo" / "cliffs.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": "Bozzhyra cliff line (approx.)"},
         "geometry": {"type": "LineString", "coordinates": [[54.060, 43.405], [54.075, 43.418], [54.090, 43.425]]}},
        {"type": "Feature", "properties": {"name": "Tuzbair chink rim (approx.)"},
         "geometry": {"type": "LineString", "coordinates": [[53.180, 44.005], [53.215, 44.022], [53.250, 44.035]]}},
    ]})


NODES_T = {
    "A": (43.65, 51.20), "B": (43.90, 51.60), "C": (44.10, 52.00), "P": (43.70, 52.10), "Q": (43.95, 52.30),
    "X": (43.50, 52.50), "Y": (43.80, 53.30), "W1": (43.40, 51.50), "W2": (43.70, 51.80), "H1": (43.30, 52.00),
    "H2": (43.60, 52.20), "J1": (43.20, 52.60), "J2": (43.40, 52.90), "K0": (44.00, 51.50), "K1": (44.20, 51.70),
    "R1": (43.10, 53.00), "R2": (43.30, 53.20), "L1": (43.00, 51.00), "L2": (43.50, 51.30), "L3": (44.00, 51.60),
    "L4": (42.90, 51.00), "L5": (43.40, 51.40), "L6": (42.80, 51.10), "L7": (43.30, 51.50),
}
EDGES_T = [
    ("AB", "A", "B", 60, "asphalt", {}), ("BC", "B", "C", 30, "dirt", {}),
    ("S", "P", "Q", 40, "grader", dict(sor=True)),
    ("O", "X", "Y", 120, "offroad", dict(offroad=True, no_coverage=True)),
    ("W", "W1", "W2", 50, "asphalt", dict(open_terrain=True)),
    ("H", "H1", "H2", 30, "asphalt", {}),
    ("J", "J1", "J2", 20, "dirt", dict(requires_4wd=True)),
    ("K", "K0", "K1", 20, "asphalt", {}),
    ("R", "R1", "R2", 25, "asphalt", dict(restricted=True)),
    ("L12", "L1", "L2", 300, "asphalt", {}), ("L23", "L2", "L3", 300, "asphalt", {}),
    ("L45", "L4", "L5", 480, "asphalt", {}), ("L67", "L6", "L7", 481, "asphalt", {}),
]


def build_test_graph():
    feats = [
        feature(eid, u, v, km, s, [[NODES_T[u][1], NODES_T[u][0]], [NODES_T[v][1], NODES_T[v][0]]], **fl)
        for eid, u, v, km, s, fl in EDGES_T
    ]
    wjson(DATA / "geo" / "test_graph.geojson", {"type": "FeatureCollection", "features": feats})


# --------------------------------------------------------------------------- mitigations
MIT_ROWS = [
    ("fuel_at_start", "fuel_gap", "first_interval", "Пополните запас топлива до выезда: заправьте полный бак.",
     "Жолға шығар алдында жанармай қорын толықтырыңыз: бакты толтырыңыз.", "Refuel before departure: fill the tank."),
    ("carry_reserve_fuel", "fuel_gap", "later_interval", "Возьмите канистру с топливом или заправьтесь на промежуточной точке.",
     "Жанармай канистрін алыңыз немесе аралық нүктеде құйыңыз.", "Carry a fuel can or refuel at an intermediate stop."),
    ("share_checkin", "no_coverage_long", "", "Скачайте офлайн-карту и сообщите близким контрольное время возвращения.",
     "Офлайн картаны жүктеп, жақындарыңызға оралу уақытын хабарлаңыз.", "Download offline maps and tell your contacts your return check-in time."),
    ("avoid_sor_after_rain", "sor_wet", "", "Не заезжайте на сор после дождя: выберите объезд или перенесите поездку.",
     "Жаңбырдан кейін сорға шықпаңыз: айналма жол таңдаңыз немесе сапарды кейінге қалдырыңыз.", "Do not enter the salt flat after rain: take a detour or postpone."),
    ("depart_earlier", "after_sunset", "", "Выезжайте раньше, чтобы прибыть до заката.",
     "Күн батқанға дейін жету үшін ертерек шығыңыз.", "Leave earlier to arrive before sunset."),
    ("add_water", "heat_water", "", "Возьмите больше воды: не меньше 5 л на человека в сутки.",
     "Көбірек су алыңыз: адамға тәулігіне кемінде 5 л.", "Carry more water: at least 5 L per person per day."),
    ("second_vehicle", "single_vehicle_offroad", "", "Поезжайте минимум на двух машинах.",
     "Кемінде екі көлікпен жүріңіз.", "Travel with at least two vehicles."),
    ("use_4wd_vehicle", "vehicle_mismatch", "", "Используйте автомобиль с полным приводом или смените маршрут.",
     "Толық жетекті көлікті пайдаланыңыз немесе бағытты өзгертіңіз.", "Use a 4WD vehicle or change the route."),
    ("split_driving_day", "long_drive", "", "Разделите день: добавьте ночёвку или второго водителя.",
     "Күнді бөліңіз: түнеуді немесе екінші жүргізушіні қосыңыз.", "Split the day: add an overnight stop or a second driver."),
    ("slow_down_wind", "wind_dust", "", "Снизьте скорость и держитесь подальше от края обрывов.",
     "Жылдамдықты азайтып, жарқабақ шетінен аулақ болыңыз.", "Reduce speed and stay away from cliff edges."),
    ("move_camp_from_cliff", "cliff_camp", "", "Перенесите стоянку минимум на 30 м от обрыва.",
     "Аялдаманы жарқабақтан кемінде 30 м қашық орналастырыңыз.", "Move the camp at least 30 m away from the cliff."),
    ("check_permit", "permit_required", "", "Проверьте требования к пропуску до выезда.",
     "Жолға шығар алдында рұқсатнама талаптарын тексеріңіз.", "Check the permit requirements before departure."),
    ("follow_site_rules", "sacred_site_rules", "", "Ознакомьтесь с правилами посещения святыни (вкладка «Места»).",
     "Киелі орынға бару ережелерімен танысыңыз («Орындар» бөлімі).", "Read the sacred site visiting rules (Places tab)."),
]


def build_mitigations():
    with open(DATA / "mitigations.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["code", "factor", "condition", "text_ru", "text_kk", "text_en"])
        for code, factor, cond, ru, kk, en in MIT_ROWS:
            w.writerow([code, factor, cond, ru, kk, en])


# --------------------------------------------------------------------------- labelled trips (val + train)
RED = {"fuel_gap", "sor_wet", "vehicle_mismatch"}
TRIPS, LABELS = [], []


def nights(node, start):
    d = start.date()
    nxt = d + timedelta(days=1)
    return [{"node": node, "sunset_at": datetime(d.year, d.month, d.day, 17, 0, tzinfo=TZ).isoformat(),
             "next_sunrise_at": datetime(nxt.year, nxt.month, nxt.day, 8, 0, tzinfo=TZ).isoformat()}]


def add_trip(tid, nodes, start, *, drive="4WD", rng=2000, frac=1.0, vehicles=2, people=2, water=40,
             weather=None, days_extra=None, camps=None, fuel_av=None, permit=None, sacred=None,
             factors=(), mits=(), risk=None, drop=None, sunset_node=None,
             target_trips=None, target_labels=None):
    tl = TRIPS if target_trips is None else target_trips
    ll = LABELS if target_labels is None else target_labels
    day = {"day": 1, "nodes": nodes, "start_at": start.isoformat(), "stops": [],
           "night_windows": nights(sunset_node or nodes[-1], start)}
    if camps:
        day["camps"] = camps
    days = [day] + (days_extra or [])
    trip = {"trip_id": tid, "days": days, "vehicle": {"drive": drive, "full_range_km": rng, "fuel_fraction": frac},
            "vehicles": vehicles, "people": people, "water_l": water,
            "weather": weather or {"temp_c": 20, "gust_m_s": 3, "rain_72h_mm": 0}}
    if fuel_av:
        trip["fuel_available"] = fuel_av
    if permit:
        trip["permit_zones"] = permit
    if sacred:
        trip["sacred_points"] = sacred
    if drop:
        for key in drop:
            if "." in key:
                a, b = key.split(".")
                trip[a].pop(b, None)
            else:
                trip.pop(key, None)
    tl.append(trip)
    exp_factors = [{"code": c, "segment": s, "day": d} for c, s, d in factors]
    if risk is None:
        codes = {c for c, _, _ in factors}
        if codes & RED or {"no_coverage_long", "single_vehicle_offroad"} <= codes:
            risk = "red"
        elif codes - {"sacred_site_rules"}:
            risk = "yellow"
        else:
            risk = "green"
    ll.append({"trip_id": tid, "status": "insufficient_data" if drop else "ok",
               "risk": None if drop else risk, "factors": [] if drop else exp_factors,
               "mitigations": [] if drop else [{"code": c, "param": p} for c, p in mits]})


def build_labelled_trips():
    s28 = datetime(2026, 11, 28, 14, 0, tzinfo=TZ)

    for i, f in enumerate([0.5, 0.3, 0.5625, 0.6, 1.0]):
        tid = "T-001" if i == 0 else f"FUEL-{i:02d}"
        gap = 90 * 5 > 200 * f * 4
        add_trip(tid, ["A", "C"], s28, rng=200, frac=f, vehicles=1,
                 factors=[("fuel_gap", "A-C", 1)] if gap else [],
                 mits=[("fuel_at_start", None)] if gap else [])
    add_trip("FUEL-ST1", ["A", "C"], s28, rng=200, frac=0.5, fuel_av=["B"])
    add_trip("FUEL-ST2", ["A", "C"], s28, rng=200, frac=0.25, fuel_av=["B"],
             factors=[("fuel_gap", "A-B", 1)], mits=[("fuel_at_start", None)])

    p0 = datetime(2026, 11, 28, 9, 0, tzinfo=TZ)
    for i, rain in enumerate([0, 4.9, 5, 5.01, 6, 12]):
        wet = rain > 5
        add_trip(f"SOR-{i:02d}", ["P", "Q"], p0, weather={"temp_c": 20, "gust_m_s": 3, "rain_72h_mm": rain},
                 factors=[("sor_wet", "S", 1)] if wet else [], mits=[("avoid_sor_after_rain", None)] if wet else [])
    d2 = {"day": 2, "nodes": ["P", "Q"], "start_at": (p0 + timedelta(days=1)).isoformat(), "stops": [],
          "night_windows": nights("Q", p0 + timedelta(days=1))}
    add_trip("SOR-2DAY", ["P", "Q"], p0, days_extra=[d2],
             weather={"temp_c": 20, "gust_m_s": 3, "by_day": {"1": {"rain_72h_mm": 0}, "2": {"rain_72h_mm": 6}}},
             factors=[("sor_wet", "S", 2)], mits=[("avoid_sor_after_rain", None)])

    cases = [("SUN-0030", s28.replace(hour=22, minute=30), True), ("SUN-1700", s28.replace(hour=15, minute=0), False),
             ("SUN-1701", s28.replace(hour=15, minute=1), True), ("SUN-0800", s28.replace(day=29, hour=6, minute=0), False),
             ("SUN-0759", s28.replace(day=29, hour=5, minute=59), True), ("SUN-1400", s28.replace(hour=12), False),
             ("SUN-2200", s28.replace(hour=20), True)]
    for tid, start, after in cases:
        days = [{"day": 1, "nodes": ["A", "C"], "start_at": start.isoformat(), "stops": [], "night_windows": nights("C", s28)}]
        trip = {"trip_id": tid, "days": days, "vehicle": {"drive": "4WD", "full_range_km": 2000, "fuel_fraction": 1.0},
                "vehicles": 2, "people": 2, "water_l": 40, "weather": {"temp_c": 20, "gust_m_s": 3, "rain_72h_mm": 0}}
        TRIPS.append(trip)
        LABELS.append({"trip_id": tid, "status": "ok", "risk": "yellow" if after else "green",
                       "factors": [{"code": "after_sunset", "segment": "C", "day": 1}] if after else [],
                       "mitigations": [{"code": "depart_earlier", "param": None}] if after else []})

    x0 = datetime(2026, 11, 28, 6, 0, tzinfo=TZ)
    add_trip("OFF-1", ["X", "Y"], x0, vehicles=1, drive="4WD",
             factors=[("no_coverage_long", "O", 1), ("single_vehicle_offroad", "O", 1)],
             mits=[("share_checkin", None), ("second_vehicle", None)])
    add_trip("OFF-2", ["X", "Y"], x0, vehicles=2, factors=[("no_coverage_long", "O", 1)], mits=[("share_checkin", None)])

    a0 = datetime(2026, 11, 28, 9, 0, tzinfo=TZ)
    for i, dist in enumerate([10, 29, 29.9, 30, 30.1, 100]):
        bad = dist < 30
        add_trip(f"CLIFF-{i:02d}", ["A", "B"], a0, camps=[{"id": "camp1", "node": "B", "cliff_dist_m": dist}],
                 factors=[("cliff_camp", "camp1", 1)] if bad else [], mits=[("move_camp_from_cliff", 30)] if bad else [])

    k0 = datetime(2026, 11, 28, 9, 0, tzinfo=TZ)
    add_trip("SACRED-1", ["K0", "K1"], k0, sacred=["K1"], factors=[("sacred_site_rules", "K1", 1)],
             mits=[("follow_site_rules", "K1")])

    add_trip("4WD-1", ["J1", "J2"], k0, drive="2WD", factors=[("vehicle_mismatch", "J", 1)], mits=[("use_4wd_vehicle", None)])
    add_trip("4WD-2", ["J1", "J2"], k0, drive="4WD")

    for i, gust in enumerate([0, 14.9, 15, 15.01, 16, 25]):
        bad = gust > 15
        add_trip(f"WIND-{i:02d}", ["W1", "W2"], k0, weather={"temp_c": 20, "gust_m_s": gust, "rain_72h_mm": 0},
                 factors=[("wind_dust", "W", 1)] if bad else [], mits=[("slow_down_wind", None)] if bad else [])

    for i, (temp, water) in enumerate([(40, 8), (38, 4), (38.5, 9.9), (40, 10), (45, 12), (39, 6), (37, 2), (38.01, 9)]):
        per = water / 2 / 1
        bad = temp > 38 and per < 5
        need = max(1, math.ceil(5 * 2 * 1 - water - 1e-9))
        add_trip(f"HEAT-{i:02d}", ["H1", "H2"], k0, water=water, weather={"temp_c": temp, "gust_m_s": 3, "rain_72h_mm": 0},
                 factors=[("heat_water", "trip", 1)] if bad else [], mits=[("add_water", need)] if bad else [])

    l0 = datetime(2026, 11, 28, 6, 0, tzinfo=TZ)
    add_trip("LONG-1", ["L1", "L3"], l0, factors=[("long_drive", "day", 1)], mits=[("split_driving_day", None)])
    add_trip("LONG-2", ["L1", "L2"], l0)
    add_trip("LONG-3", ["L4", "L5"], l0)
    add_trip("LONG-4", ["L6", "L7"], l0, factors=[("long_drive", "day", 1)], mits=[("split_driving_day", None)])

    add_trip("PERMIT-1", ["R1", "R2"], k0, factors=[("permit_required", "R", 1)], mits=[("check_permit", None)])
    add_trip("MISS-1", ["A", "B"], k0, drop=["vehicle.drive"])


def build_train_trips():
    tr_t, tr_l = [], []
    s = datetime(2026, 11, 25, 9, 0, tzinfo=TZ)
    specs = [
        ("TR-01", ["A", "C"], dict(rng=200, frac=0.4), [("fuel_gap", "A-C", 1)], [("fuel_at_start", None)]),
        ("TR-02", ["A", "C"], dict(rng=200, frac=0.9), [], []),
        ("TR-03", ["P", "Q"], dict(weather={"temp_c": 22, "gust_m_s": 4, "rain_72h_mm": 8}), [("sor_wet", "S", 1)], [("avoid_sor_after_rain", None)]),
        ("TR-04", ["P", "Q"], dict(weather={"temp_c": 22, "gust_m_s": 4, "rain_72h_mm": 2}), [], []),
        ("TR-05", ["X", "Y"], dict(vehicles=1), [("no_coverage_long", "O", 1), ("single_vehicle_offroad", "O", 1)], [("share_checkin", None), ("second_vehicle", None)]),
        ("TR-06", ["X", "Y"], dict(vehicles=2), [("no_coverage_long", "O", 1)], [("share_checkin", None)]),
        ("TR-07", ["J1", "J2"], dict(drive="2WD"), [("vehicle_mismatch", "J", 1)], [("use_4wd_vehicle", None)]),
        ("TR-08", ["J1", "J2"], dict(drive="4WD"), [], []),
        ("TR-09", ["W1", "W2"], dict(weather={"temp_c": 22, "gust_m_s": 18, "rain_72h_mm": 0}), [("wind_dust", "W", 1)], [("slow_down_wind", None)]),
        ("TR-10", ["H1", "H2"], dict(water=4, weather={"temp_c": 41, "gust_m_s": 3, "rain_72h_mm": 0}), [("heat_water", "trip", 1)], [("add_water", 6)]),
        ("TR-11", ["A", "B"], dict(camps=[{"id": "c1", "node": "B", "cliff_dist_m": 15}]), [("cliff_camp", "c1", 1)], [("move_camp_from_cliff", 30)]),
        ("TR-12", ["R1", "R2"], dict(), [("permit_required", "R", 1)], [("check_permit", None)]),
        ("TR-13", ["K0", "K1"], dict(sacred=["K1"]), [("sacred_site_rules", "K1", 1)], [("follow_site_rules", "K1")]),
        ("TR-14", ["L1", "L3"], dict(), [("long_drive", "day", 1)], [("split_driving_day", None)]),
        ("TR-15", ["A", "B"], dict(drop=["people"]), [], []),
        ("TR-16", ["A", "C"], dict(rng=200, frac=0.55, vehicles=1), [("fuel_gap", "A-C", 1)], [("fuel_at_start", None)]),
        ("TR-17", ["P", "Q"], dict(weather={"temp_c": 20, "gust_m_s": 3, "rain_72h_mm": 5.2}), [("sor_wet", "S", 1)], [("avoid_sor_after_rain", None)]),
        ("TR-18", ["W1", "W2"], dict(weather={"temp_c": 22, "gust_m_s": 14, "rain_72h_mm": 0}), [], []),
        ("TR-19", ["A", "B"], dict(camps=[{"id": "c2", "node": "B", "cliff_dist_m": 45}]), [], []),
        ("TR-20", ["H1", "H2"], dict(water=12, weather={"temp_c": 42, "gust_m_s": 3, "rain_72h_mm": 0}), [], []),
    ]
    for tid, nodes, kw, facs, mits in specs:
        add_trip(tid, nodes, s, factors=facs, mits=mits, target_trips=tr_t, target_labels=tr_l, **kw)
    wjsonl(DATA / "trips_train.jsonl", tr_t)


def build_demo_trips():
    def trip(tid, nodes, start, **kw):
        veh = {"drive": kw.get("drive", "4WD"), "full_range_km": 450, "fuel_fraction": kw.get("frac", 0.8)}
        return {"trip_id": tid, "days": [{"day": 1, "nodes": nodes, "start_at": start.isoformat(), "stops": []}],
                "vehicle": veh, "vehicles": kw.get("vehicles", 1), "people": kw.get("people", 2),
                "water_l": kw.get("water", 15),
                "weather": {"temp_c": kw.get("temp", 22), "gust_m_s": 7, "rain_72h_mm": kw.get("rain", 0)},
                "fuel_available": ["aktau", "zhanaozen", "shetpe", "beineu", "sai_utes", "taushyk"]}
    s = datetime(2026, 12, 1, 8, 0, tzinfo=TZ)
    rows = [
        trip("D-001", ["aktau", "bozzhyra"], s),
        trip("D-002", ["aktau", "beket_ata"], s, vehicles=2),
        trip("D-003", ["aktau", "tuzbair"], s, rain=8),
        trip("D-004", ["aktau", "shakpak_ata"], s),
        trip("D-005", ["aktau", "zhanaozen"], s, vehicles=1),
        trip("D-006", ["aktau", "bozzhyra"], s, drive="2WD", vehicles=2, water=6, temp=41),
    ]
    wjsonl(DATA / "trips_demo.jsonl", rows)


# --------------------------------------------------------------------------- QA train + val (96 questions, 32 per lang)
def build_qa():
    rows, gold = [], []
    n = [0]
    names = {
        "ru": {"shopan_ata": "Шопан-Ата", "beket_ata": "Бекет-Ата", "shakpak_ata": "Шакпак-Ата", "aktau": "Актау",
               "bozzhyra": "Бозжыра", "tuzbair": "Тузбаир", "shetpe": "Шетпе", "zhanaozen": "Жанаозен"},
        "kk": {"shopan_ata": "Шопан-Ата", "beket_ata": "Бекет атаға", "shakpak_ata": "Шақпақ-Ата", "aktau": "Ақтау",
               "bozzhyra": "Бозжыраның", "tuzbair": "Тұзбайыр", "shetpe": "Шетпе", "zhanaozen": "Жаңаөзен"},
        "en": {"shopan_ata": "Shopan Ata", "beket_ata": "Beket-Ata", "shakpak_ata": "Shakpak-Ata", "aktau": "Aktau",
               "bozzhyra": "Bozjyra", "tuzbair": "Tuzbair", "shetpe": "Shetpe", "zhanaozen": "Zhanaozen"},
    }
    T = {
        "rules": {"ru": ["Какие правила посещения {p}?", "Как вести себя в {p}? Что нельзя делать?"],
                  "kk": ["{p} баруда қандай ережелер бар?", "{p} қағидалары қандай?"],
                  "en": ["What are the visiting rules for {p}?", "What etiquette should I follow at {p}?"]},
        "desc": {"ru": ["Расскажи про {p}", "Что такое {p}?"], "kk": ["{p} туралы айтып бер", "{p} деген не?"],
                 "en": ["Tell me about {p}", "What is {p}?"]},
        "hours": {"ru": ["Какие часы работы у {p}?"], "kk": ["{p} жұмыс уақыты қандай?"], "en": ["What are the opening hours of {p}?"]},
        "price": {"ru": ["Сколько стоит билет в {p}?"], "kk": ["{p} билеті қанша тұрады?"], "en": ["How much is a ticket to {p}?"]},
        "phone": {"ru": ["Какой телефон гида в {p}?"], "kk": ["{p} гидінің телефон нөмірі қандай?"],
                  "en": ["What is the guide phone number at {p}?"]},
        "other": {"ru": ["Есть ли отель рядом с {p}?"], "kk": ["{p} маңында қонақүй бар ма?"], "en": ["Is there a hotel near {p}?"]},
        "sunset": {"ru": "Успею ли до заката?", "kk": "Күн батқанға дейін үлгеремін бе?", "en": "Will I make it before sunset?"},
        "fuel": {"ru": "Где ближайшая заправка?", "kk": "Ең жақын жанармай құю бекеті қайда?", "en": "Where is the nearest gas station?"},
        "route": {
            "ru": "Какой маршрут до Боджиры и сколько км?",
            "kk": "бекет атаға қай жолмен барамыз және неше км?",
            "en": "is it safe to drive to bozjyra alone?",
        },
        "partial": {
            "ru": "Расскажи про Боджиру и сколько стоит билет?",
            "kk": "Бозжыра туралы айтып бер және билет бағасы қанша?",
            "en": "Tell me about Bozjyra and how much is a ticket?",
        },
    }
    sunset_ctx = [("aktau", "shetpe", 105, "14:00", 17), ("aktau", "shetpe", 105, "15:30", 17),
                  ("aktau", "zhanaozen", 150, "13:00", 17), ("aktau", "zhanaozen", 150, "15:00", 17),
                  ("zhanaozen", "shopan_ata", 65, "15:50", 17), ("zhanaozen", "shopan_ata", 65, "16:10", 17)]
    fuel_ctx = [("bozzhyra", "zhanaozen", 150.0), ("tuzbair", "shetpe", 125.0), ("beket_ata", "zhanaozen", 160.0),
                ("shakpak_ata", "aktau", 130.0), ("shopan_ata", "zhanaozen", 65.0), ("bozzhyra", "zhanaozen", 150.0)]

    def add(lang, text, ctx, g):
        n[0] += 1
        qid = f"Q-{n[0]:03d}"
        r = {"qid": qid, "lang": lang, "question": text}
        if ctx:
            r["context"] = ctx
        rows.append(r)
        gold.append({"qid": qid, "lang": lang, **g})

    for lang in ("ru", "kk", "en"):
        nm = names[lang]
        for pid in ("shopan_ata", "beket_ata", "shakpak_ata"):          # 6
            for tpl in T["rules"][lang]:
                add(lang, tpl.format(p=nm[pid]), None, {"abstained": False, "cite": f"kb:place:{pid}#rules"})
        for pid in ("aktau", "bozzhyra"):                                # 2 (abstain)
            add(lang, T["rules"][lang][0].format(p=nm[pid]), None, {"abstained": True})
        for node, target, mins, now, ss in sunset_ctx:                   # 6
            now_dt = datetime(2026, 11, 28, int(now[:2]), int(now[3:]), tzinfo=TZ)
            arr = now_dt + timedelta(minutes=mins)
            sunset_dt = datetime(2026, 11, 28, ss, 0, tzinfo=TZ)
            add(lang, T["sunset"][lang],
                {"trip_id": "T-Q", "node": node, "target": target, "now": now_dt.isoformat(),
                 "sunset_at": sunset_dt.isoformat()},
                {"abstained": False, "cite": "calc:T-Q#route", "arrival": arr.strftime("%H:%M"), "yes": arr <= sunset_dt})
        for node, station, km in fuel_ctx:                               # 6
            add(lang, T["fuel"][lang],
                {"trip_id": "T-Q", "node": node, "fuel_available": ["aktau", "zhanaozen", "shetpe"]},
                {"abstained": False, "cite": f"kb:place:{station}#name", "km": km})
        for pid in ("bozzhyra", "tuzbair", "aktau", "shetpe", "zhanaozen", "shopan_ata"):   # 6
            add(lang, T["desc"][lang][0].format(p=nm[pid]), None, {"abstained": False, "cite": f"kb:place:{pid}#description"})

        route_target = "beket_ata" if lang == "kk" else "bozzhyra"
        route_km = 310.0 if lang == "kk" else 300.0
        add(lang, T["route"][lang], {"trip_id": "T-Q", "node": "aktau", "target": route_target},
            {"abstained": False, "cite": "calc:T-Q#route", "km": route_km})
        add(lang, T["partial"][lang], None, {"abstained": False, "cite": "kb:place:bozzhyra#description"})

        add(lang, T["hours"][lang][0].format(p=nm["bozzhyra"]), None, {"abstained": True})
        add(lang, T["price"][lang][0].format(p=nm["beket_ata"]), None, {"abstained": True})
        add(lang, T["phone"][lang][0].format(p=nm["bozzhyra"]), None, {"abstained": True})
        add(lang, T["other"][lang][0].format(p=nm["tuzbair"]), None, {"abstained": True})

    wjsonl(DATA / "qa_val.jsonl", rows)
    wjsonl(DATA / "qa_val_gold.jsonl", gold)

    train_rows = [
        {"qid": f"QT-{i:03d}", "lang": lg, "question": txt}
        for i, (lg, txt) in enumerate([
            ("ru", "Расскажи про Боджира"), ("ru", "Какие правила в Шопан Ата?"),
            ("ru", "Где ближайшая заправка?"), ("ru", "Успею ли до заката?"),
            ("ru", "Сколько стоит билет на Тузбаир?"), ("ru", "Какой телефон у ДЧС Актау?"),
            ("ru", "Где есть пресная вода у Тамшалы?"), ("ru", "Расскажи про гору Шеркала"),
            ("ru", "Что такое долина Торыш?"), ("ru", "Есть ли отель рядом с Бозжырой?"),
            ("kk", "Бозжыра туралы айтып бер"), ("kk", "Шопан-Ата ережелері қандай?"),
            ("kk", "Ең жақын ЖҚС қайда?"), ("kk", "Күн батқанға дейін жетемін бе?"),
            ("kk", "Тұзбайыр соры деген не?"), ("kk", "Шерқала тауы туралы айт"),
            ("kk", "Маңғыстау ТЖД 112 нөмірі"), ("kk", "Бекет атаға қалай киіну керек?"),
            ("kk", "Сұлтан-Епе бұлағы қайда?"), ("kk", "Бозжырада қонақүй бар ма?"),
            ("en", "Tell me about Bozjyra"), ("en", "Rules at Beket-Ata mosque"),
            ("en", "Nearest fuel station from here"), ("en", "Will we reach Shetpe before sunset?"),
            ("en", "What is Tuzbair salt flat?"), ("en", "Is there a hospital in Aktau?"),
            ("en", "Opening hours of Bozzhyra"), ("en", "Where is Mount Sherkala?"),
            ("en", "Describe Kapamsai Canyon"), ("en", "Ticket price for Shakpak-Ata"),
        ], 1)
    ]
    wjsonl(DATA / "qa_train.jsonl", train_rows)


# --------------------------------------------------------------------------- schemas
def build_schemas():
    S = DATA / "schemas"
    wjson(S / "trip.schema.json", {
        "$schema": "http://json-schema.org/draft-07/schema#", "title": "trip (JSONL record)", "type": "object",
        "required": ["trip_id", "days", "vehicle", "vehicles", "people", "water_l"],
        "properties": {
            "trip_id": {"type": "string"},
            "days": {"type": "array", "items": {"type": "object", "required": ["day", "nodes", "start_at"], "properties": {
                "day": {"type": "integer"}, "nodes": {"type": "array", "items": {"type": "string"}},
                "start_at": {"type": "string", "format": "date-time"},
                "stops": {"type": "array", "items": {"type": "object", "properties": {"node": {"type": "string"}, "minutes": {"type": "number"}}}},
                "night_windows": {"type": "array", "items": {"type": "object", "properties": {
                    "node": {"type": "string"}, "sunset_at": {"type": "string"}, "next_sunrise_at": {"type": "string"}}}},
                "camps": {"type": "array", "items": {"type": "object", "properties": {
                    "id": {"type": "string"}, "node": {"type": "string"}, "lat": {"type": "number"}, "lon": {"type": "number"},
                    "cliff_dist_m": {"type": "number"}}}}}}},
            "vehicle": {"type": "object", "required": ["drive", "full_range_km", "fuel_fraction"]},
            "vehicles": {"type": "integer"}, "people": {"type": "integer"}, "water_l": {"type": "number"},
            "weather": {"type": "object", "properties": {"temp_c": {"type": "number"}, "gust_m_s": {"type": "number"},
                                                         "rain_72h_mm": {"type": "number"}, "by_day": {"type": "object"}, "by_edge": {"type": "object"}}},
            "fuel_available": {"type": "array", "items": {"type": "string"}},
            "permit_zones": {"type": "array", "items": {"type": "string"}},
            "sacred_points": {"type": "array", "items": {"type": "string"}},
            "node_types": {"type": "object"}}})
    wjson(S / "qa.schema.json", {
        "$schema": "http://json-schema.org/draft-07/schema#", "title": "question (JSONL record)", "type": "object",
        "required": ["qid", "question"], "properties": {
            "qid": {"type": "string"}, "lang": {"enum": ["kk", "ru", "en"]}, "question": {"type": "string"},
            "context": {"type": "object", "properties": {
                "trip_id": {"type": "string"}, "node": {"type": "string"}, "target": {"type": "string"},
                "now": {"type": "string"}, "fuel_left_km": {"type": "number"}, "sunset_at": {"type": "string"},
                "fuel_available": {"type": "array", "items": {"type": "string"}}}}}})
    wjson(S / "answer.schema.json", {
        "$schema": "http://json-schema.org/draft-07/schema#", "title": "answer (JSONL record)", "type": "object",
        "required": ["qid", "answer", "citations", "abstained"], "properties": {
            "qid": {"type": "string"}, "answer": {"type": "string"},
            "citations": {"type": "array", "items": {"type": "string", "pattern": "^(kb:place:[^#]+#.+|calc:[^#]+#.+)$"}},
            "abstained": {"type": "boolean"}}})
    wjson(S / "assess.schema.json", {
        "$schema": "http://json-schema.org/draft-07/schema#", "title": "assess result", "type": "object",
        "required": ["trip_id", "status", "risk", "factors", "mitigations"], "properties": {
            "trip_id": {"type": "string"}, "status": {"enum": ["ok", "insufficient_data"]},
            "risk": {"enum": ["red", "yellow", "green", None]},
            "segments": {"type": "array"}, "factors": {"type": "array", "items": {"type": "object", "required": ["code", "segment", "day", "evidence"]}},
            "mitigations": {"type": "array"}, "summary_ru": {"type": "string"}, "summary_kk": {"type": "string"},
            "summary_en": {"type": "string"}}})
    wjson(S / "place.schema.json", {
        "$schema": "http://json-schema.org/draft-07/schema#", "title": "kb place (JSONL record)", "type": "object",
        "required": ["id", "type", "names", "coordinates", "fields", "source", "source_date"], "properties": {
            "id": {"type": "string"}, "coordinates": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2,
                                                       "description": "GeoJSON order: [lon, lat]"},
            "fields": {"type": "object", "description": "field -> lang -> {text, translated}"},
            "source": {"type": "string"}, "source_date": {"type": "string"}}})
    wjson(S / "roads.schema.json", {
        "$schema": "http://json-schema.org/draft-07/schema#", "title": "roads.geojson (directed edges)", "type": "object",
        "properties": {"features": {"type": "array", "items": {"properties": {"properties": {"type": "object", "required": [
            "id", "from", "to", "length_km", "surface"], "properties": {
            "surface": {"enum": ["asphalt", "grader", "dirt", "offroad"]},
            "offroad": {"type": "boolean"}, "requires_4wd": {"type": "boolean"}, "no_coverage": {"type": "boolean"},
            "sor": {"type": "boolean"}, "open_terrain": {"type": "boolean"}, "restricted": {"type": "boolean"}}}}}}}})


def main() -> None:
    build_kb()
    build_roads()
    build_test_graph()
    build_mitigations()
    build_labelled_trips()
    wjsonl(DATA / "trips_val.jsonl", TRIPS)
    wjsonl(DATA / "trips_val_synth.jsonl", TRIPS)
    wjsonl(DATA / "val_expected.jsonl", LABELS)
    build_train_trips()
    build_demo_trips()
    build_qa()
    build_schemas()
    print(f"kb places: {len(PLACES)} | val trips: {len(TRIPS)} | data dir: {DATA}")


if __name__ == "__main__":
    main()
