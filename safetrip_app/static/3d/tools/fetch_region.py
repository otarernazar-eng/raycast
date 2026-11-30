#!/usr/bin/env python3
"""Скачивает «цифровой макет» Мангистау для 3D-брифинга. Запустить ОДИН РАЗ, пока есть интернет (~5–10 мин).

  python tools/fetch_region.py                 # все места из списка PLACES
  python tools/fetch_region.py --only bozzhyra tuzbair
  python tools/fetch_region.py --imagery 2016  # снимки с лицензией CC BY 4.0 (по умолчанию 2020, CC BY-NC-SA 4.0)

Что скачивается (только открытые данные):
  1. Координаты мест и дороги / обрывы / солончаки — OpenStreetMap через Overpass API (ODbL).
  2. Рельеф — AWS Terrain Tiles (SRTM/GMTED2010 — USGS, ETOPO1 — NOAA), около 30 м.
  3. Спутниковая подложка — Sentinel-2 cloudless от EOX (около 10 м; содержит изменённые данные Copernicus Sentinel).

Результат: папки region/ (обзор области) и places/<id>/ (детальный макет каждого места) + places/index.json.
Если место не нашлось в OSM, скрипт скажет об этом; координаты можно задать вручную в places_override.json:
  {"bozzhyra": {"lat": 43.41, "lon": 54.07}}
Только стандартная библиотека Python.
"""
import argparse
import csv
import datetime as dt
import gzip
import io
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
UA = {"User-Agent": "SafeTrip-Mangystau-hackathon/1.0 (offline tourist safety prototype)"}
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
DEM_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
SAT_URL = "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-{year}_3857/default/g/{z}/{y}/{x}.jpg"
REGION = (41.0, 49.5, 46.3, 56.6)  # S, W, N, E — Мангистауская область с запасом

# id, kk, ru, en, основы названий для поиска (буквальные подстроки, без regex), радиус макета (км), ограничение поиска (S,W,N,E)
PLACES = [
    ("bozzhyra", "Бозжыра", "Бозжыра", "Bozzhyra", ["бозжыр", "бозжир", "босжир", "боджир", "bozzhyr", "bozjyr", "boszhir", "bozzhir", "bozjir"], 7, (43.3, 53.9, 43.6, 54.25)),
    ("tuzbair", "Тұзбайыр", "Тузбаир", "Tuzbair", ["тузбаир", "тұзбайыр", "тузбайыр", "tuzbair", "tuzbaiyr"], 8, (43.95, 53.05, 44.15, 53.35)),
    ("beket_ata", "Бекет Ата", "Бекет-Ата (Огланды)", "Beket-Ata (Oglandy)", ["бекет-ата", "бекет ата", "бекетата", "beket-ata", "beket ata"], 3, (43.0, 54.0, 44.5, 56.0)),
    ("shakpak_ata", "Шақпақ Ата", "Шакпак-Ата", "Shakpak-Ata", ["шакпак", "шақпақ", "shakpak"], 3, None),
    ("shopan_ata", "Шопан Ата", "Шопан-Ата", "Shopan-Ata", ["шопан", "shopan"], 3, None),
    ("sherkala", "Шерқала", "Шеркала", "Sherkala", ["шеркала", "шерқала", "sherkala"], 4, (44.2, 51.9, 44.32, 52.1)),
    ("torysh", "Торыш", "Торыш (долина шаров)", "Torysh (Valley of Balls)", ["торыш", "torysh"], 3, None),
    ("airakty", "Айрақты", "Айракты", "Airakty", ["айракты", "айрақты", "airakty"], 4, None),
    ("karagie", "Қарақия ойысы", "Впадина Карагие", "Karagiye Depression", ["карагие", "қарақия", "karagiye", "karagie"], 8, None),
    ("kyzylkup", "Қызылқұп", "Кызылкуп", "Kyzylkup", ["кызылкуп", "қызылқұп", "kyzylkup"], 4, None),
]
# Запасные координаты, подтверждённые источником (используются, только если OSM не нашёл место)
FALLBACK = {"torysh": (44.3614, 51.5611, "Wikipedia: Torysh"),
            "bozzhyra": (43.4326, 54.0768, "середина видовых точек: wildticketasia.com, t-j.ru (audit/viewpoints.geojson)"),
            "tuzbair": (44.0511, 53.2121, "сор 44°00′43″ 53°12′24″ и верхние смотровые (wildticketasia.com), Komoot"),
            "sherkala": (44.25639, 52.00611, "Wikipedia: Sherkala")}
NAME_TAGS = ("name", "name:ru", "name:kk", "name:en", "alt_name", "int_name", "old_name")
GOOD_KEYS = ("tourism", "natural", "historic", "amenity", "place", "religion", "leisure")


def http_get(url, data=None, timeout=180):
    req = urllib.request.Request(url, data=data, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def overpass(query):
    body = urllib.parse.urlencode({"data": query}).encode()
    last = None
    for ep in OVERPASS:
        for attempt in range(2):
            try:
                return json.loads(http_get(ep, body))
            except Exception as ex:  # noqa: BLE001
                last = ex
                time.sleep(3 + 5 * attempt)
    raise RuntimeError(f"Overpass недоступен: {last}")


def lon2x(lon, z): return int((lon + 180) / 360 * 2 ** z)
def lat2y(lat, z): return int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * 2 ** z)


def bbox_around(lat, lon, km):
    dlat = km / 110.54
    dlon = km / (111.32 * math.cos(math.radians(lat)))
    return [lon - dlon, lat - dlat, lon + dlon, lat + dlat]  # W, S, E, N


def fetch_tiles(url_tpl, bbox, z, out_dir, ext, **fmt):
    w, s, e, n = bbox
    x0, x1, y0, y1 = lon2x(w, z), lon2x(e, z), lat2y(n, z), lat2y(s, z)
    tiles = [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
    ok = 0
    for x, y in tiles:
        dst = os.path.join(out_dir, str(z), str(x), f"{y}.{ext}")
        if os.path.exists(dst) and os.path.getsize(dst) > 0:
            ok += 1
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        for attempt in range(3):
            try:
                data = http_get(url_tpl.format(z=z, x=x, y=y, **fmt), timeout=40)
                with open(dst, "wb") as f:
                    f.write(data)
                ok += 1
                break
            except Exception as ex:  # noqa: BLE001
                if attempt == 2:
                    print(f"    ! {z}/{x}/{y}: {ex}")
                time.sleep(1 + attempt)
    return {"zoom": z, "x_range": [x0, x1], "y_range": [y0, y1], "ok": ok, "total": len(tiles)}


def rel_polygons(el):
    """relation (out geom) → список колец Polygon: внешние way склеиваются в замкнутые кольца по общим концам."""
    parts = [[(round(p["lon"], 6), round(p["lat"], 6)) for p in m.get("geometry") or []]
             for m in el.get("members", []) if m.get("type") == "way" and m.get("role", "outer") in ("outer", "") and m.get("geometry")]
    rings = []
    while parts:
        ring = parts.pop(0)
        changed = True
        while ring[0] != ring[-1] and changed:
            changed = False
            for i, q in enumerate(parts):
                if q[0] == ring[-1]: ring += q[1:]
                elif q[-1] == ring[-1]: ring += q[::-1][1:]
                elif q[-1] == ring[0]: ring = q[:-1] + ring
                elif q[0] == ring[0]: ring = q[::-1][:-1] + ring
                else: continue
                parts.pop(i); changed = True; break
        if len(ring) > 3 and ring[0] == ring[-1]:
            rings.append([list(c) for c in ring])
    return rings


def to_geojson(elements, kind):
    """OSM ways и relations (out geom) → GeoJSON. Замкнутые ways и мультиполигоны с площадными тегами → Polygon."""
    feats = []
    for el in elements:
        if el.get("type") == "relation" and kind == "salt":
            tags = el.get("tags", {})
            for k, ring in enumerate(rel_polygons(el)):
                feats.append({"type": "Feature", "id": f"osm:relation/{el['id']}#{k}", "geometry": {"type": "Polygon", "coordinates": [ring]},
                              "properties": {t: v for t, v in tags.items() if t in ("natural", "wetland", "landuse", "name", "name:ru", "name:kk")}})
            continue
        geom = el.get("geometry")
        if el.get("type") != "way" or not geom:
            continue
        coords = [[round(p["lon"], 6), round(p["lat"], 6)] for p in geom]
        tags = el.get("tags", {})
        closed = len(coords) > 3 and coords[0] == coords[-1]
        if kind == "salt" and closed:
            g = {"type": "Polygon", "coordinates": [coords]}
        else:
            g = {"type": "LineString", "coordinates": coords}
        keep = {k: v for k, v in tags.items() if k in ("highway", "surface", "tracktype", "name", "name:ru", "name:kk",
                                                        "natural", "wetland", "smoothness", "4wd_only", "access")}
        feats.append({"type": "Feature", "id": f"osm:way/{el['id']}", "geometry": g, "properties": keep})
    return {"type": "FeatureCollection", "features": feats}


def pick_place(cands, constraint, hint):
    def score(c):
        tags = c.get("tags", {})
        s = sum(2 for k in GOOD_KEYS if k in tags)
        if tags.get("tourism") in ("attraction", "viewpoint") or "natural" in tags or "historic" in tags:
            s += 3
        if tags.get("amenity") in ("fuel", "cafe", "restaurant", "shop") or "shop" in tags:
            s -= 6  # «Кафе Бозжыра» в Актау — не то место
        if tags.get("tourism") in ("hotel", "guest_house", "hostel", "motel") or "highway" in tags or "building" in tags:
            s -= 6  # одноимённый отель или улица
        if hint:
            dkm = math.hypot((hint[0] - c["lat"]) * 111.1, (hint[1] - c["lon"]) * 111.3 * math.cos(math.radians(hint[0])))
            s -= dkm / 5  # 5 км от подсказки = −1 балл
        return s
    if constraint:
        S, W, N, E = constraint
        cands = [c for c in cands if S <= c["lat"] <= N and W <= c["lon"] <= E]
    return max(cands, key=score) if cands else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--imagery", default="2020", choices=["2016", "2018", "2019", "2020", "2021", "2022", "2023", "2024"])
    ap.add_argument("--no-sat", action="store_true", help="без спутниковой подложки (только рельеф)")
    ap.add_argument("--dem-zoom", type=int, default=13)
    ap.add_argument("--sat-zoom", type=int, default=14)
    ap.add_argument("--opencellid-token", help="бесплатный ключ opencellid.org: точные координаты вышек (MCC 401, Казахстан)")
    a = ap.parse_args()
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=5))).isoformat(timespec="seconds")
    sat_license = "CC BY 4.0" if a.imagery == "2016" else "CC BY-NC-SA 4.0"
    sat_attr = f"Sentinel-2 cloudless {a.imagery} by EOX IT Services GmbH (contains modified Copernicus Sentinel data), {sat_license}"
    dem_attr = "Рельеф: SRTM и GMTED2010 — USGS; ETOPO1 — NOAA; AWS Terrain Tiles (Tilezen Joerd)"
    osm_attr = "© участники OpenStreetMap, ODbL"
    places = [p for p in PLACES if not a.only or p[0] in a.only]
    override = {}
    ov_path = os.path.join(ROOT, "places_override.json")
    if os.path.exists(ov_path):
        override = json.load(open(ov_path, encoding="utf-8"))

    # 1. Координаты мест из OSM одним запросом
    print("1/5 Ищу места в OpenStreetMap…")
    stems = sorted({v for p in places for st in p[4] for v in (st, st[:1].upper() + st[1:], st.title(), st.upper())})
    big = "|".join(stems)  # только буквальные строки: регистронезависимость Overpass для кириллицы ненадёжна
    S, W, N, E = REGION
    q = f'[out:json][timeout:180];(' + "".join(
        f'nwr["{t}"~"{big}"]({S},{W},{N},{E});' for t in ("name", "name:ru", "name:kk", "name:en")) + ');out center tags;'
    els = overpass(q).get("elements", [])
    for el in els:
        if "center" in el:
            el["lat"], el["lon"] = el["center"]["lat"], el["center"]["lon"]
    index = []
    for pid, kk, ru, en, pst, radius, constraint in places:
        cands = [el for el in els if "lat" in el and any(st in el.get("tags", {}).get(t, "").lower() for t in NAME_TAGS for st in pst)]
        hint = FALLBACK.get(pid, (None,))[:2] if pid in FALLBACK else None
        best = pick_place(cands, constraint, hint)
        if pid in override:
            lat, lon, src = override[pid]["lat"], override[pid]["lon"], "places_override.json"
        elif best:
            lat, lon = best["lat"], best["lon"]
            src = f"OSM {best['type']}/{best['id']} «{next((best.get('tags', {}).get(t) for t in NAME_TAGS if best.get('tags', {}).get(t)), '')}»"
        elif pid in FALLBACK:
            lat, lon, src = FALLBACK[pid]
        else:
            print(f"   ✗ {ru}: не найдено в OSM — задайте координаты в places_override.json")
            continue
        others = len(cands) - 1 if best else 0
        print(f"   ✓ {ru}: {lat:.5f}, {lon:.5f}  ← {src}" + (f"  (ещё кандидатов: {others}, проверьте)" if others > 0 else ""))
        index.append({"id": pid, "name_kk": kk, "name_ru": ru, "name_en": en, "lat": lat, "lon": lon,
                      "radius_km": radius, "bbox": bbox_around(lat, lon, radius), "coord_source": src})
    if not index:
        sys.exit("Ни одно место не найдено.")

    # 2. Дороги, обрывы, солончаки вокруг каждого места
    print("2/5 Дороги, обрывы и солончаки (OSM)…")
    for p in index:
        w, s, e, n = p["bbox"]
        bb = f"({s},{w},{n},{e})"
        q = (f'[out:json][timeout:180];(way["highway"]{bb};way["natural"="cliff"]{bb};'
             f'nwr["natural"~"wetland|salt_pond|mud|bare_rock|scree"]{bb};nwr["landuse"="salt_pond"]{bb};);out geom tags;')
        qb = (f'[out:json][timeout:180];(nwr["building"]{bb};nwr["landuse"="farmyard"]{bb};'
              f'node["place"~"^(hamlet|isolated_dwelling|farm)$"]{bb};);out center tags;')
        els = overpass(q).get("elements", [])
        d = os.path.join(ROOT, "places", p["id"])
        os.makedirs(d, exist_ok=True)
        roads = to_geojson([x for x in els if "highway" in x.get("tags", {})], "road")
        cliffs = to_geojson([x for x in els if x.get("tags", {}).get("natural") == "cliff"], "cliff")
        salt = to_geojson([x for x in els if x.get("tags", {}).get("natural") in ("wetland", "salt_pond", "mud")
                           or x.get("tags", {}).get("landuse") == "salt_pond"], "salt")
        bels = overpass(qb).get("elements", [])
        buildings = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "id": f"osm:{e['type']}/{e['id']}", "properties": {k: v for k, v in e.get("tags", {}).items() if k in ("building", "landuse", "place", "name", "name:kk", "name:ru")},
             "geometry": {"type": "Point", "coordinates": [round(c["lon"], 6), round(c["lat"], 6)]}}
            for e in bels for c in [e.get("center") or e] if "lat" in c]}
        for name, fc in (("roads", roads), ("cliffs", cliffs), ("salt", salt), ("buildings", buildings)):
            json.dump(fc, open(os.path.join(d, f"{name}.geojson"), "w", encoding="utf-8"), ensure_ascii=False)
        print(f"   {p['name_ru']}: дорог {len(roads['features'])}, обрывов {len(cliffs['features'])}, солончаков {len(salt['features'])}, построек {len(buildings['features'])}")
        time.sleep(2)  # бережём общий сервер Overpass

    # 3. Рельеф и снимки для каждого места
    print("3/5 Рельеф и спутниковые снимки мест…")
    for p in index:
        d = os.path.join(ROOT, "places", p["id"])
        dem = fetch_tiles(DEM_URL, p["bbox"], a.dem_zoom, os.path.join(d, "dem"), "png")
        sat = None if a.no_sat else fetch_tiles(SAT_URL, p["bbox"], a.sat_zoom, os.path.join(d, "sat"), "jpg", year=a.imagery)
        meta = {"id": p["id"], "name_kk": p["name_kk"], "name_ru": p["name_ru"], "name_en": p["name_en"],
                "center": [p["lon"], p["lat"]], "bbox": p["bbox"], "dem": {**dem, "path": "dem", "ext": "png"},
                "sat": {**sat, "path": "sat", "ext": "jpg"} if sat else None,
                "layers": {"roads": "roads.geojson", "cliffs": "cliffs.geojson", "salt": "salt.geojson", "buildings": "buildings.geojson"},
                "attribution": " · ".join(x for x in (dem_attr, None if a.no_sat else sat_attr, osm_attr) if x),
                "coord_source": p["coord_source"], "downloaded_at": now}
        json.dump(meta, open(os.path.join(d, "meta.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print(f"   {p['name_ru']}: рельеф {dem['ok']}/{dem['total']}" + (f", снимки {sat['ok']}/{sat['total']}" if sat else ""))

    # 4. Обзор всей области (крупно)
    print("4/5 Обзорный макет области…")
    lats = [p["lat"] for p in index] + [43.6525]   # + Актау (старт маршрута, Wikipedia)
    lons = [p["lon"] for p in index] + [51.1575]
    pad = 0.35
    rb = [min(lons) - pad, min(lats) - pad, max(lons) + pad, max(lats) + pad]
    rd = os.path.join(ROOT, "region")
    dem = fetch_tiles(DEM_URL, rb, 9, os.path.join(rd, "dem"), "png")
    sat = None if a.no_sat else fetch_tiles(SAT_URL, rb, 9, os.path.join(rd, "sat"), "jpg", year=a.imagery)
    rmeta = {"id": "region", "name_kk": "Маңғыстау", "name_ru": "Мангистау", "name_en": "Mangystau", "bbox": rb,
             "dem": {**dem, "path": "dem", "ext": "png"}, "sat": {**sat, "path": "sat", "ext": "jpg"} if sat else None,
             "layers": {}, "attribution": " · ".join(x for x in (dem_attr, None if a.no_sat else sat_attr, osm_attr) if x),
             "downloaded_at": now}
    os.makedirs(rd, exist_ok=True)
    json.dump(rmeta, open(os.path.join(rd, "meta.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    json.dump(index, open(os.path.join(ROOT, "places", "index.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    # 5. Вышки связи и основные дороги области — для оценки, где пропадает сеть
    print("5/5 Вышки связи и дороги области…")
    S2, W2, N2, E2 = rb[1] - 0.5, rb[0] - 0.5, rb[3] + 0.5, rb[2] + 0.5
    towers, src = [], []
    if a.opencellid_token:
        try:
            raw = http_get(f"https://opencellid.org/ocid/downloads?token={a.opencellid_token}&type=mcc&file=401.csv.gz", timeout=600)
            for r in csv.reader(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(raw)), encoding="utf-8")):
                try:
                    lon, lat = float(r[6]), float(r[7])
                except (ValueError, IndexError):
                    continue  # заголовок или битая строка
                if S2 <= lat <= N2 and W2 <= lon <= E2:
                    towers.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(lon, 5), round(lat, 5)]},
                                   "properties": {"radio": r[0], "src": "opencellid", "range_m": int(float(r[8] or 0))}})
            src.append("OpenCelliD (CC BY-SA 4.0)")
            print(f"   OpenCelliD: {len(towers)} сот")
        except Exception as ex:  # noqa: BLE001
            print(f"   ! OpenCelliD: {ex}")
    q = (f'[out:json][timeout:180];(node["tower:type"="communication"]({S2},{W2},{N2},{E2});'
         f'node["communication:mobile_phone"="yes"]({S2},{W2},{N2},{E2});'
         f'nwr["man_made"~"^(mast|tower)$"]["tower:type"="communication"]({S2},{W2},{N2},{E2}););out center;')  # мачты без признака связи (освещение, факелы промысла) не берём
    osm_t = overpass(q).get("elements", [])
    towers += [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [c["lon"], c["lat"]]},
                "properties": {"src": "osm", "osm": f"{e['type']}/{e['id']}"}} for e in osm_t for c in [e.get("center") or e] if "lat" in c]
    src.append("OpenStreetMap (ODbL)")
    print(f"   OSM: {len(osm_t)} вышек/мачт")
    json.dump({"type": "FeatureCollection", "properties": {"sources": src, "downloaded_at": now}, "features": towers},
              open(os.path.join(rd, "towers.geojson"), "w", encoding="utf-8"), ensure_ascii=False)
    q = f'[out:json][timeout:240];way["highway"~"^(trunk|primary|secondary|tertiary|unclassified)$"]({rb[1]},{rb[0]},{rb[3]},{rb[2]});out geom tags;'
    rroads = to_geojson(overpass(q).get("elements", []), "road")
    json.dump(rroads, open(os.path.join(rd, "roads.geojson"), "w", encoding="utf-8"), ensure_ascii=False)
    S3, W3, N3, E3 = S2, W2, N2, E2
    q = (f'[out:json][timeout:240];('
         f'node["place"~"^(city|town|village|hamlet|isolated_dwelling)$"]({S3},{W3},{N3},{E3});'
         f'nwr["amenity"~"^(fuel|hospital|clinic|doctors|police)$"]({S3},{W3},{N3},{E3});'
         f'nwr["emergency"~"^(ambulance_station|rescue_station)$"]({S3},{W3},{N3},{E3});'
         f'nwr["man_made"="water_well"]({S3},{W3},{N3},{E3});nwr["natural"="spring"]({S3},{W3},{N3},{E3});'
         f'nwr["amenity"="drinking_water"]({S3},{W3},{N3},{E3});'
         f'nwr["tourism"~"^(camp_site|guest_house|hotel|alpine_hut)$"]({S3},{W3},{N3},{E3}););out center tags;')
    def kind(tg):
        if "place" in tg: return "settlement"
        a = tg.get("amenity", "")
        if a == "fuel": return "fuel"
        if a in ("hospital", "clinic", "doctors") or tg.get("emergency"): return "medical"
        if a == "police": return "police"
        if tg.get("man_made") == "water_well" or tg.get("natural") == "spring" or a == "drinking_water": return "water"
        return "lodging"
    pois = []
    for e in overpass(q).get("elements", []):
        c = e.get("center") or e
        if "lat" not in c:
            continue
        tg = e.get("tags", {})
        pois.append({"type": "Feature", "id": f"osm:{e['type']}/{e['id']}",
                     "properties": {"kind": kind(tg), "place": tg.get("place"), "name": tg.get("name"), "name_kk": tg.get("name:kk"),
                                    "name_ru": tg.get("name:ru"), "name_en": tg.get("name:en"), "phone": tg.get("phone")},
                     "geometry": {"type": "Point", "coordinates": [round(c["lon"], 6), round(c["lat"], 6)]}})
    json.dump({"type": "FeatureCollection", "properties": {"source": "OpenStreetMap (ODbL)", "downloaded_at": now}, "features": pois},
              open(os.path.join(rd, "poi.geojson"), "w", encoding="utf-8"), ensure_ascii=False)
    from collections import Counter
    print("   объекты:", dict(Counter(f["properties"]["kind"] for f in pois)))
    rmeta["layers"] = {"roads": "roads.geojson", "towers": "towers.geojson"}
    json.dump(rmeta, open(os.path.join(rd, "meta.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"   дорог области: {len(rroads['features'])}")
    if not a.opencellid_token:
        print("   Совет: с ключом OpenCelliD (--opencellid-token) оценка связи точнее — в OSM в степи отмечены не все вышки.")
    size = sum(os.path.getsize(os.path.join(dp, f)) for base in ("places", "region")
               for dp, _, fs in os.walk(os.path.join(ROOT, base)) for f in fs)
    print(f"Готово: мест {len(index)}, размер {size / 1e6:.1f} МБ. Запуск: python serve.py → http://localhost:8080")


if __name__ == "__main__":
    main()
