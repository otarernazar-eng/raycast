#!/usr/bin/env python3
"""Скачивает тайлы рельефа (Terrarium PNG) для 3D-брифинга. Запускать ОДИН РАЗ, пока есть интернет.

Только стандартная библиотека Python, работает на Windows/macOS/Linux.

Примеры:
  python tools/fetch_dem.py --from-geojson ../data/geo/roads.geojson
  python tools/fetch_dem.py --bbox 53.85 43.30 54.20 43.55 --zoom 12

Источник: AWS Open Data «Terrain Tiles» (Tilezen Joerd). Для Казахстана это
SRTM и GMTED2010 (USGS) и ETOPO1 (NOAA). Указание источника обязательно и
записывается в tiles/meta.json, просмотрщик показывает его на экране.
"""
import argparse
import datetime as dt
import json
import math
import os
import sys
import time
import urllib.request

URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
ATTRIBUTION = ("Рельеф: SRTM и GMTED2010 предоставлены USGS; ETOPO1 предоставлен NOAA; "
               "тайлы: Tilezen Joerd / AWS Open Data Terrain Tiles")


def lonlat_to_tile(lon, lat, z):
    n = 2 ** z
    x = int((lon + 180.0) / 360.0 * n)
    lat_r = math.radians(lat)
    y = int((1.0 - math.asinh(math.tan(lat_r)) / math.pi) / 2.0 * n)
    return x, y


def coords_iter(obj):
    """Обходит все пары координат в GeoJSON-объекте любой вложенности."""
    if isinstance(obj, dict):
        if obj.get("type") == "FeatureCollection":
            for f in obj.get("features", []):
                yield from coords_iter(f)
        elif obj.get("type") == "Feature":
            yield from coords_iter(obj.get("geometry") or {})
        elif "coordinates" in obj:
            yield from coords_iter(obj["coordinates"])
    elif isinstance(obj, list):
        if len(obj) >= 2 and all(isinstance(v, (int, float)) for v in obj[:2]):
            yield obj[0], obj[1]
        else:
            for item in obj:
                yield from coords_iter(item)


def bbox_from_geojson(paths, pad_km):
    lons, lats = [], []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            for lon, lat in coords_iter(json.load(f)):
                lons.append(lon)
                lats.append(lat)
    if not lons:
        sys.exit("В GeoJSON не найдено координат")
    pad_lat = pad_km / 110.54
    pad_lon = pad_km / (111.32 * math.cos(math.radians(sum(lats) / len(lats))))
    return [min(lons) - pad_lon, min(lats) - pad_lat, max(lons) + pad_lon, max(lats) + pad_lat]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bbox", nargs=4, type=float, metavar=("W", "S", "E", "N"),
                    help="долгота мин, широта мин, долгота макс, широта макс")
    ap.add_argument("--from-geojson", nargs="+", help="взять охват из GeoJSON (граф, маршрут)")
    ap.add_argument("--pad-km", type=float, default=3.0, help="поле вокруг охвата, км")
    ap.add_argument("--zoom", type=int, default=12, help="12 ≈ 30 м/пиксель на широте Мангистау")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "tiles"))
    ap.add_argument("--max-tiles", type=int, default=400)
    a = ap.parse_args()

    if a.bbox:
        bbox = a.bbox
    elif a.from_geojson:
        bbox = bbox_from_geojson(a.from_geojson, a.pad_km)
    else:
        sys.exit("Укажите --bbox или --from-geojson")
    w, s, e, n = bbox
    if not (w < e and s < n):
        sys.exit(f"Некорректный bbox: {bbox}")

    z = a.zoom
    x0, y0 = lonlat_to_tile(w, n, z)
    x1, y1 = lonlat_to_tile(e, s, z)
    tiles = [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
    if len(tiles) > a.max_tiles:
        sys.exit(f"{len(tiles)} тайлов — слишком много. Уменьшите --zoom или охват (или поднимите --max-tiles).")
    print(f"Охват {bbox}, zoom {z}: {len(tiles)} тайлов")

    ok = 0
    for i, (x, y) in enumerate(tiles, 1):
        dst = os.path.join(a.out, str(z), str(x), f"{y}.png")
        if os.path.exists(dst) and os.path.getsize(dst) > 0:
            ok += 1
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        req = urllib.request.Request(URL.format(z=z, x=x, y=y), headers={"User-Agent": "SafeTrip-3D/1.0"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = r.read()
                with open(dst, "wb") as f:
                    f.write(data)
                ok += 1
                break
            except Exception as ex:  # noqa: BLE001
                if attempt == 2:
                    print(f"  ! {z}/{x}/{y}: {ex}")
                time.sleep(1 + attempt)
        print(f"\r  {i}/{len(tiles)}", end="", flush=True)
    print()

    meta = {
        "bbox": bbox, "zoom": z, "x_range": [x0, x1], "y_range": [y0, y1],
        "encoding": "terrarium", "source_url": URL, "attribution": ATTRIBUTION,
        "downloaded_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=5))).isoformat(timespec="seconds"),
        "tiles_ok": ok, "tiles_total": len(tiles),
    }
    with open(os.path.join(a.out, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print(f"Готово: {ok}/{len(tiles)} тайлов → {os.path.abspath(a.out)}")
    if ok < len(tiles):
        sys.exit("Часть тайлов не скачалась — запустите скрипт ещё раз (уже скачанные пропускаются).")


if __name__ == "__main__":
    main()
