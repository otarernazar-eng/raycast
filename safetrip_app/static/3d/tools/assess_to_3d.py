#!/usr/bin/env python3
"""Превращает результат `safetrip assess` в слои 3D-брифинга (route.geojson и risks.geojson).

Расстояния и уровни НЕ пересчитываются: всё берётся из assess.jsonl. Граф нужен
только для геометрии: где на карте лежит ребро, участок или точка.

  python tools/assess_to_3d.py --assess ../assess_val.jsonl --trip T-001 \
      --roads ../data/geo/roads.geojson --mitigations ../data/mitigations.csv \
      [--kb ../data/kb/places.jsonl] [--layers ../data/geo/sor.geojson ../data/geo/cliffs.geojson]
"""
import argparse
import csv
import heapq
import json
import os
import shutil
import sys

RED_CODES = {"fuel_gap", "sor_wet", "vehicle_mismatch"}
INFO_CODES = {"sacred_site_rules"}

NAMES = {
    "fuel_gap": ("Жанармай жетпеуі мүмкін", "Не хватит топлива", "Fuel gap"),
    "no_coverage_long": ("Ұзақ байланыссыз учаске", "Долго без связи", "Long stretch without coverage"),
    "sor_wet": ("Жаңбырдан кейінгі сор", "Мокрый солончак", "Wet salt flat"),
    "after_sunset": ("Күн батқаннан кейін келу", "Прибытие после заката", "Arrival after sunset"),
    "heat_water": ("Ыстық, су аз", "Жара и мало воды", "Heat, not enough water"),
    "single_vehicle_offroad": ("Бір көлік жолсызда", "Одна машина на бездорожье", "Single vehicle off-road"),
    "vehicle_mismatch": ("Толық жетек қажет", "Нужен полный привод", "4WD required"),
    "long_drive": ("Ұзақ жүргізу", "Слишком долго за рулём", "Long drive"),
    "wind_dust": ("Қатты жел, шаң", "Сильный ветер, пыль", "Strong wind, dust"),
    "cliff_camp": ("Тұрақ жарға жақын", "Стоянка у обрыва", "Camp near cliff"),
    "permit_required": ("Рұқсат қажет", "Нужен пропуск", "Permit required"),
    "sacred_site_rules": ("Қасиетті орын ережелері", "Правила святыни", "Sacred site rules"),
}


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def prop(p, *keys):
    for k in keys:
        if k in p and p[k] not in (None, ""):
            return p[k]
    return None


def load_graph(path):
    with open(path, encoding="utf-8") as f:
        fc = json.load(f)
    edges, nodes, adj = {}, {}, {}
    for ft in fc.get("features", []):
        p = ft.get("properties") or {}
        geom = ft.get("geometry") or {}
        coords = geom.get("coordinates") or []
        if geom.get("type") == "MultiLineString":
            coords = [c for part in coords for c in part]
        eid = str(prop(p, "id", "edge_id") or ft.get("id"))
        u = prop(p, "from", "u", "start", "source", "from_node", "start_node")
        v = prop(p, "to", "v", "end", "target", "to_node", "end_node")
        if u is None or v is None or not coords:
            continue
        u, v = str(u), str(v)
        length = float(prop(p, "length_km", "length", "len_km") or 0)
        edges[eid] = {"id": eid, "u": u, "v": v, "coords": coords, "len": length, "props": p}
        nodes.setdefault(u, coords[0])
        nodes.setdefault(v, coords[-1])
        adj.setdefault(u, []).append(eid)
    return edges, nodes, adj


def shortest_path(edges, adj, src, dst):
    """Кратчайший путь по длине; при равенстве — лексикографически первая последовательность ID рёбер (п. 4.1)."""
    best = {src: (0.0, [])}
    pq = [(0.0, [], src)]
    while pq:
        d, path, n = heapq.heappop(pq)
        if n == dst:
            return path
        if (d, path) > best.get(n, (float("inf"), [])):
            continue
        for eid in adj.get(n, []):
            e = edges[eid]
            cand = (d + e["len"], path + [eid])
            if cand < best.get(e["v"], (float("inf"), [])):
                best[e["v"]] = cand
                heapq.heappush(pq, (cand[0], cand[1], e["v"]))
    return None


def load_mitigations(path):
    """Тексты мер по коду фактора. Колонки распознаются по названию (kk/ru/en, factor/condition)."""
    out = {}
    if not path or not os.path.exists(path):
        return out
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            low = {k.lower(): (v or "") for k, v in row.items() if k}
            texts = {}
            for lang in ("kk", "ru", "en"):
                for k, v in low.items():
                    if k in (lang, f"text_{lang}", f"{lang}_text", f"title_{lang}") and v:
                        texts[lang] = v
            factor_field = " ".join(v for k, v in low.items() if "factor" in k or "condition" in k)
            code = low.get("code") or low.get("mitigation") or ""
            for f_code in NAMES:
                if f_code in factor_field:
                    out.setdefault(f_code, []).append({"code": code, **texts})
    return out


def load_places(path):
    if not path or not os.path.exists(path):
        return {}
    return {str(r.get("id")): r for r in load_jsonl(path)}


def evidence_text(ev):
    if not isinstance(ev, dict):
        return ""
    return ", ".join(f"{k}={v}" for k, v in ev.items())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--assess", required=True)
    ap.add_argument("--trip", required=True)
    ap.add_argument("--roads", required=True)
    ap.add_argument("--trips", help="trips.jsonl — чтобы восстановить порядок обязательных точек")
    ap.add_argument("--mitigations")
    ap.add_argument("--kb")
    ap.add_argument("--layers", nargs="*", default=[], help="geo/sor.geojson, geo/cliffs.geojson и т.п.")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "data"))
    a = ap.parse_args()

    rec = next((r for r in load_jsonl(a.assess) if str(r.get("trip_id")) == a.trip), None)
    if rec is None:
        sys.exit(f"В {a.assess} нет поездки {a.trip}")
    edges, nodes, adj = load_graph(a.roads)
    mit = load_mitigations(a.mitigations)
    places = load_places(a.kb)

    # 1. Последовательность рёбер маршрута: из assess (если команда её выводит) или из графа по обязательным точкам.
    path_edges = rec.get("path") or rec.get("edges") or []
    legs = []
    trip = None
    if a.trips:
        trip = next((t for t in load_jsonl(a.trips) if str(t.get("trip_id")) == a.trip), None)
    if not path_edges and trip:
        for day in trip.get("days", []):
            ns = [str(n) for n in day.get("nodes", [])]
            for s, t in zip(ns, ns[1:]):
                p = shortest_path(edges, adj, s, t) or []
                legs.append({"id": f"{s}-{t}", "day": day.get("day"), "edges": p})
                path_edges += p
    if not path_edges:
        for seg in rec.get("segments", []):
            sid = str(seg.get("id", ""))
            if sid in edges:
                path_edges.append(sid)
            elif "-" in sid:
                s, t = sid.split("-", 1)
                p = shortest_path(edges, adj, s, t) or []
                legs.append({"id": sid, "edges": p})
                path_edges += p
    if not path_edges:
        sys.exit("Не удалось восстановить маршрут: передайте --trips или выводите path в assess.")
    missing = [e for e in path_edges if e not in edges]
    if missing:
        print(f"  ! рёбер нет в графе: {missing[:5]}… — пропускаю их", file=sys.stderr)
        path_edges = [e for e in path_edges if e in edges]
    leg_by_id = {lg["id"]: lg["edges"] for lg in legs}

    def edges_for(loc):
        loc = str(loc)
        if loc in edges:
            return [loc]
        if loc in leg_by_id:
            return leg_by_id[loc]
        if "-" in loc:
            s, t = loc.split("-", 1)
            if s in nodes and t in nodes:
                return shortest_path(edges, adj, s, t) or []
        return []

    # 2. Риск на каждом ребре = худший фактор, привязанный к нему.
    edge_level = {e: "green" for e in path_edges}
    risks = []
    for fct in rec.get("factors", []):
        code = fct.get("code")
        loc = fct.get("segment") or fct.get("point") or fct.get("node") or fct.get("id")
        lvl = "red" if code in RED_CODES else ("info" if code in INFO_CODES else "yellow")
        es = edges_for(loc) if loc is not None else []
        for e in es:
            if e in edge_level and lvl != "info":
                if lvl == "red" or edge_level[e] == "green":
                    edge_level[e] = lvl
        if es:
            mid = edges[es[len(es) // 2]]["coords"]
            coord = mid[len(mid) // 2]
        elif loc is not None and str(loc) in nodes:
            coord = nodes[str(loc)]
        else:  # фактор уровня дня (long_drive) — ставим в конец маршрута
            coord = edges[path_edges[-1]]["coords"][-1]
        kk, ru, en = NAMES.get(code, (code, code, code))
        place_id = (fct.get("evidence") or {}).get("place_id") if isinstance(fct.get("evidence"), dict) else None
        cite = f"kb:place:{place_id}#rules" if place_id else f"calc:{a.trip}#factors"
        extra = {}
        if place_id and place_id in places:
            extra["rules"] = places[place_id].get("rules")
        m = (mit.get(code) or [{}])[0]
        risks.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": coord[:2]},
            "properties": {
                "code": code, "level": lvl, "location": loc, "day": fct.get("day"),
                "name_kk": kk, "name_ru": ru, "name_en": en,
                "evidence": evidence_text(fct.get("evidence")),
                "mitigation_code": m.get("code"),
                "mitigation_kk": m.get("kk"), "mitigation_ru": m.get("ru"), "mitigation_en": m.get("en"),
                "citation": cite, **extra,
            },
        })

    route = [{
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": [c[:2] for c in edges[e]["coords"]]},
        "properties": {"edge": e, "level": edge_level[e], "surface": prop(edges[e]["props"], "surface", "покрытие")},
    } for e in path_edges]

    os.makedirs(a.out, exist_ok=True)
    head = {"trip_id": a.trip, "risk": rec.get("risk"),
            "summary_kk": rec.get("summary_kk"), "summary_ru": rec.get("summary_ru"), "summary_en": rec.get("summary_en")}
    with open(os.path.join(a.out, "route.geojson"), "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "properties": head, "features": route}, f, ensure_ascii=False)
    with open(os.path.join(a.out, "risks.geojson"), "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": risks}, f, ensure_ascii=False)
    lay_dir = os.path.join(a.out, "layers")
    os.makedirs(lay_dir, exist_ok=True)
    names = []
    for p in a.layers:
        shutil.copy(p, os.path.join(lay_dir, os.path.basename(p)))
        names.append(os.path.basename(p))
    with open(os.path.join(lay_dir, "index.json"), "w", encoding="utf-8") as f:
        json.dump(names, f)
    print(f"{a.trip}: уровень {rec.get('risk')}, рёбер {len(route)}, факторов {len(risks)}, слоёв {len(a.layers)} → {os.path.abspath(a.out)}")


if __name__ == "__main__":
    main()
