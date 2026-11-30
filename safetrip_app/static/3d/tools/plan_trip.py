#!/usr/bin/env python3
"""Маршрут по дорогам OSM: старт → несколько мест подряд. Результат — data/route.geojson для 3D-просмотрщика
(тот же формат, что у assess_to_3d.py): маршрут рисуется на макете области, по нему работает «Пролёт по маршруту».

  python tools/plan_trip.py --places places/index.json --roads region/roads.geojson \
      --start 43.6532,51.1975 --only sherkala tuzbair bozzhyra --out data

Что считается: кратчайший по времени путь по графу дорог OSM (trunk…unclassified, скачивает fetch_region.py).
Время — оценка по средней скорости типа покрытия (асфальт 80 км/ч, грунт 35 км/ч, бездорожье 15 км/ч), а не прогноз.
Если до места нет дороги в данных (в OSM грунтовок часто нет), последний отрезок — прямая по бездорожью,
помеченная level=yellow и offroad=true; если граф не связан — level=red и no_road_found=true. Выдумывать дорогу скрипт не будет.
Только стандартная библиотека.
"""
import argparse
import glob
import heapq
import json
import math
import os

PAVED = {"motorway", "trunk", "primary", "secondary", "tertiary", "motorway_link", "trunk_link", "primary_link", "secondary_link"}
BAD_SURFACE = ("unpaved", "ground", "dirt", "sand", "gravel", "compacted", "earth", "fine_gravel", "mud", "grass")


def hav(a, b):  # м, точки (lon, lat)
    r = 6371008.8
    p1, p2 = math.radians(a[1]), math.radians(b[1])
    dp, dl = p2 - p1, math.radians(b[0] - a[0])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def speed_kmh(props):
    hw = props.get("highway", "")
    if hw in PAVED and not any(x in (props.get("surface") or "") for x in BAD_SURFACE):
        return 80.0
    return 35.0


def key(c):
    return (round(c[0], 5), round(c[1], 5))


def build_graph(fc):
    adj, pos = {}, {}
    for f in fc.get("features", []):
        g = f.get("geometry") or {}
        lines = [g["coordinates"]] if g.get("type") == "LineString" else (g["coordinates"] if g.get("type") == "MultiLineString" else [])
        sp = speed_kmh(f.get("properties") or {})
        paved = sp >= 80
        for cs in lines:
            for a, b in zip(cs, cs[1:]):
                ka, kb = key(a), key(b)
                if ka == kb:
                    continue
                pos[ka], pos[kb] = (a[0], a[1]), (b[0], b[1])
                d = hav(a, b)
                t = d / (sp / 3.6)
                adj.setdefault(ka, []).append((kb, d, t, paved))
                adj.setdefault(kb, []).append((ka, d, t, paved))
    return adj, pos


def dijkstra(adj, src, dst):
    dist, prev, pq = {src: 0.0}, {}, [(0.0, src)]
    while pq:
        t, u = heapq.heappop(pq)
        if u == dst:
            break
        if t > dist.get(u, 1e18):
            continue
        for v, d, tt, paved in adj.get(u, []):
            nt = t + tt
            if nt < dist.get(v, 1e18):
                dist[v], prev[v] = nt, (u, d, paved)
                heapq.heappush(pq, (nt, v))
    if dst not in dist:
        return None
    path, u = [], dst
    while u != src:
        p, d, paved = prev[u]
        path.append((p, u, d, paved))
        u = p
    return list(reversed(path))


def nearest(pos, pt):
    best, bd = None, 1e18
    for k, p in pos.items():
        d = hav(p, pt)
        if d < bd:
            best, bd = k, d
    return best, bd


def fmt_h(h):
    m = int(round(h * 60))
    return f"{m // 60} ч {m % 60:02d} мин" if m >= 60 else f"{m} мин"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--places", default="places/index.json")
    ap.add_argument("--roads", nargs="+", default=None, help="по умолчанию region/roads.geojson + places/*/roads.geojson (там и грунтовки track)")
    ap.add_argument("--viewpoints", default="data/viewpoints.geojson", help="цели внутри мест: смотровые (kind=viewpoint); без файла — центр места")
    ap.add_argument("--start", default="43.6525,51.1575", help="lat,lon старта (по умолчанию центр Актау, Wikipedia)")
    ap.add_argument("--start-name", default="Актау")
    ap.add_argument("--only", nargs="+", help="id мест (из places/index.json), по умолчанию все")
    ap.add_argument("--order", choices=["auto", "given"], default="auto", help="auto — ближайшее следующее; given — как перечислено")
    ap.add_argument("--offroad-kmh", type=float, default=15.0)
    ap.add_argument("--out", default="data")
    ap.add_argument("--trip-id", default="SafeTrip-3")
    a = ap.parse_args()

    places = json.load(open(a.places, encoding="utf-8"))
    if a.only:
        byid = {p["id"]: p for p in places}
        miss = [i for i in a.only if i not in byid]
        if miss:
            raise SystemExit(f"Нет таких мест в {a.places}: {miss}. Есть: {sorted(byid)}")
        places = [byid[i] for i in a.only]
    lat0, lon0 = map(float, a.start.split(","))
    start = {"id": "start", "name_ru": a.start_name, "lat": lat0, "lon": lon0}
    road_files = a.roads or (["region/roads.geojson"] + sorted(glob.glob("places/*/roads.geojson")))
    feats_all = []
    for rf in road_files:
        if os.path.exists(rf):
            feats_all += json.load(open(rf, encoding="utf-8")).get("features", [])
    adj, pos = build_graph({"features": feats_all})
    vps = {}
    if os.path.exists(a.viewpoints):
        for f in json.load(open(a.viewpoints, encoding="utf-8")).get("features", []):
            pr = f.get("properties") or {}
            if pr.get("kind") == "viewpoint" and pr.get("place"):
                vps.setdefault(pr["place"], []).append(((f["geometry"]["coordinates"][0], f["geometry"]["coordinates"][1]), pr.get("name_ru", pr.get("id"))))
    if not adj:
        raise SystemExit("В roads.geojson нет дорог. Сначала: python tools/fetch_region.py")

    stops, left, cur = [start], list(places), (lon0, lat0)
    while left:
        nxt = left.pop(0) if a.order == "given" else min(left, key=lambda p: hav(cur, (p["lon"], p["lat"])))
        if a.order == "auto":
            left.remove(nxt)
        if vps.get(nxt["id"]):
            (lon_t, lat_t), vname = min(vps[nxt["id"]], key=lambda v: nearest(pos, v[0])[1])
            nxt = {**nxt, "lon": lon_t, "lat": lat_t, "target": vname}
        stops.append(nxt)
        cur = (nxt["lon"], nxt["lat"])

    feats, legs, warns = [], [], []
    tot_m = tot_h = 0.0
    for s, e in zip(stops, stops[1:]):
        ps, pe = (s["lon"], s["lat"]), (e["lon"], e["lat"])
        ks, ds = nearest(pos, ps)
        ke, de = nearest(pos, pe)
        path = dijkstra(adj, ks, ke)
        name_s, name_e = s.get("name_ru", s["id"]), e.get("name_ru", e["id"])
        leg = {"from": name_s, "to": name_e, "road_km": 0.0, "offroad_km": 0.0, "hours": 0.0}
        parts = []
        if ds > 50:
            parts.append(([ps, pos[ks]], "offroad" if ds <= 1500 else "none"))
        if path is None:
            warns.append(f"{name_s} → {name_e}: в данных нет связной дороги между точками. Отрезок показан прямой и помечен красным.")
            parts.append(([pos[ks], pos[ke]], "none"))
        else:
            run, kind = [pos[path[0][0]]], "paved" if path[0][3] else "dirt"
            for p, u, d, paved in path:
                k2 = "paved" if paved else "dirt"
                if k2 != kind:
                    parts.append((run, kind)); run, kind = [pos[p]], k2
                run.append(pos[u])
            parts.append((run, kind))
        if de > 50:
            parts.append(([pos[ke], pe], "offroad" if de <= 1500 else "none"))
            if de > 1500:
                warns.append(f"{name_e}: последние {de / 1000:.1f} км до цели — нет дороги в данных OSM. Линия показывает только направление, не путь (может пересекать обрыв).")
        for cs, kind in parts:
            m = sum(hav(x, y) for x, y in zip(cs, cs[1:]))
            h = 0.0 if kind == "none" else m / ({"paved": 80, "dirt": 35, "offroad": a.offroad_kmh}[kind] * 1000)
            leg["offroad_km" if kind in ("offroad", "none") else "road_km"] += m / 1000
            leg["hours"] += h
            tot_m += m; tot_h += h
            level = {"paved": "green", "dirt": "yellow", "offroad": "yellow", "none": "red"}[kind]
            feats.append({"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[round(c[0], 6), round(c[1], 6)] for c in cs]},
                          "properties": {"level": level, "surface": kind, "leg": f"{name_s} → {name_e}", "km": round(m / 1000, 2),
                                         "offroad": kind in ("offroad", "none"), "no_road_found": kind == "none", "target": e.get("target")}})
        legs.append(leg)
        print(f"{name_s} → {name_e}: по дороге {leg['road_km']:.0f} км, без дороги {leg['offroad_km']:.1f} км, ~{fmt_h(leg['hours'])}")

    names = " → ".join(x.get("name_ru", x["id"]) for x in stops)
    gap = sum(l["offroad_km"] for l in legs)
    ru = (f"{names}. По дорогам {tot_m / 1000 - gap:.0f} км, ~{fmt_h(tot_h)} в пути без остановок (оценка по типу покрытия, не прогноз)."
          + (f" Без дороги в данных: {gap:.1f} км." if gap > 0.5 else ""))
    head = {"trip_id": a.trip_id, "summary_ru": ru, "summary_kk": ru, "summary_en": f"{' → '.join(x.get('name_en') or x.get('name_ru', x['id']) for x in stops)}. {tot_m / 1000:.0f} km, ~{tot_h:.1f} h driving, estimated from surface type.",
            "legs": legs, "sources": "OpenStreetMap (ODbL)"}
    os.makedirs(a.out, exist_ok=True)
    json.dump({"type": "FeatureCollection", "properties": head, "features": feats}, open(os.path.join(a.out, "route.geojson"), "w", encoding="utf-8"), ensure_ascii=False)
    rp = os.path.join(a.out, "risks.geojson")
    if not os.path.exists(rp):
        json.dump({"type": "FeatureCollection", "features": []}, open(rp, "w", encoding="utf-8"))
    print(ru)
    for w in warns:
        print("  ⚠", w)


if __name__ == "__main__":
    main()
