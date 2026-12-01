"""Чёткие снимки (~0.9 м/пикс.) вокруг уже скачанных мест — для режима «прогулка» и VR.

Сначала нужен обычный fetch_region.py (рельеф, Sentinel-2 ~10 м, дороги). Этот скрипт ничего из
этого не перекачивает: он берёт places/<id>/meta.json, докачивает тайлы Esri World Imagery
(зум 17 по умолчанию) в квадрате радиусом --km вокруг центра места и дописывает в meta.json
поле "sat_hi". Макет-стол по-прежнему рисуется с обзорной подложки; чёткие тайлы
подставляются под ноги, когда вы «встаёте» на рельеф (walk.js).

Запуск (нужен интернет, один раз):
  python tools/fetch_hires.py                    # все скачанные места, 2.5 км вокруг центра
  python tools/fetch_hires.py --only bozzhyra --km 4

Объём: зум 17, 2.5 км — около 500–600 тайлов и 15–40 МБ на место.
Лицензия: снимки Esri World Imagery (Source: Esri, Maxar, Earthstar Geographics, GIS User
Community) — для некоммерческого демо с подписью источника; для продукта нужен договор
с Esri или другой источник. Подпись выводится в нижней строке 3D-страницы.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from fetch_region import ROOT, bbox_around, fetch_tiles  # noqa: E402

HI_URL = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
HI_ATTR = "Снимки вблизи: Esri World Imagery (Esri, Maxar, Earthstar Geographics, GIS User Community)"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="*", help="id мест (bozzhyra tuzbair sherkala …); по умолчанию все скачанные")
    ap.add_argument("--km", type=float, default=2.5, help="радиус квадрата вокруг центра места, км")
    ap.add_argument("--zoom", type=int, default=17, choices=[16, 17, 18], help="16 ≈ 1.7 м, 17 ≈ 0.9 м, 18 ≈ 0.4 м/пикс.")
    a = ap.parse_args()

    pdir = os.path.join(ROOT, "places")
    ids = a.only or sorted(d for d in os.listdir(pdir) if os.path.isfile(os.path.join(pdir, d, "meta.json"))) if os.path.isdir(pdir) else []
    if not ids:
        sys.exit("Нет скачанных мест. Сначала: python tools/fetch_region.py --only bozzhyra tuzbair sherkala")
    for pid in ids:
        mp = os.path.join(pdir, pid, "meta.json")
        if not os.path.isfile(mp):
            print(f"   ! {pid}: нет {mp} — сначала fetch_region.py --only {pid}")
            continue
        meta = json.load(open(mp, encoding="utf-8"))
        lon, lat = meta["center"]
        bb = bbox_around(lat, lon, a.km)
        print(f"{meta.get('name_ru', pid)}: зум {a.zoom}, {a.km} км вокруг центра…", flush=True)
        t = fetch_tiles(HI_URL, bb, a.zoom, os.path.join(pdir, pid, "sat_hi"), "jpg")
        if t["ok"] == 0:
            print(f"   ! {pid}: ни одного тайла (нет интернета или сервер недоступен) — meta.json не меняю")
            continue
        meta["sat_hi"] = {**t, "path": "sat_hi", "ext": "jpg", "bbox": bb}
        if HI_ATTR not in (meta.get("attribution") or ""):
            meta["attribution"] = " · ".join(x for x in (meta.get("attribution"), HI_ATTR) if x)
        json.dump(meta, open(mp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print(f"   ✓ {t['ok']}/{t['total']} тайлов")
    print("Готово. Откройте место в 3D и нажмите «Встать здесь» — вблизи будет чёткий снимок.")


if __name__ == "__main__":
    main()
