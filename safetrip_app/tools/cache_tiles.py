"""Pre-caches Esri World Imagery satellite tiles for Mangystau so the map works with no internet.

    python tools/cache_tiles.py          # caches regional z=6..11 + z=12..13 around key hubs
Imagery licence: Esri World Imagery terms apply — attribution is shown in README.
"""

from __future__ import annotations

import math
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
TILES = ROOT / "static" / "tiles"
FULL_BBOX = (42.0, 49.8, 46.0, 56.0)  # south, west, north, east (all 106 places)
CORE_BBOX = (42.7, 50.0, 45.2, 55.0)  # core peninsula & Ustyurt plateaus
HUBS = (
    (43.6532, 51.1975),  # Aktau
    (43.3412, 52.8619),  # Zhanaozen
    (44.1667, 52.1167),  # Shetpe
    (45.3167, 55.2000),  # Beineu
    (44.5065, 50.2639),  # Fort-Shevchenko
    (43.2000, 51.6500),  # Kuryk
    (43.4150, 54.0700),  # Bozzhyra
    (43.5950, 54.0750),  # Beket-Ata
    (43.5256, 53.3917),  # Shopan-Ata
    (44.0583, 53.1917),  # Tuzbair
    (44.4286, 51.1408),  # Shakpak-Ata
    (44.2575, 52.0033),  # Sherkala
    (43.3680, 53.3930),  # Senek
    (44.3300, 53.4100),  # Sai-Utes
)


def deg2num(lat: float, lon: float, z: int):
    n = 2.0 ** z
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
    return x, y


def fetch(item) -> int:
    z, x, y, p = item
    url = f"https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
    try:
        r = requests.get(url, timeout=12, headers={"User-Agent": "SafeTripMangystau/1.0 (offline cache)"})
        if r.status_code == 200 and len(r.content) >= 400:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(r.content)
            return 1
    except Exception:
        pass
    return 0


def _collect_bbox(bbox, z: int, seen: set, jobs: list) -> None:
    s, w, n, e = bbox
    x1, y1 = deg2num(n, w, z)
    x2, y2 = deg2num(s, e, z)
    for x in range(min(x1, x2), max(x1, x2) + 1):
        for y in range(min(y1, y2), max(y1, y2) + 1):
            key = (z, x, y)
            if key in seen:
                continue
            seen.add(key)
            p = TILES / str(z) / str(x) / f"{y}.jpg"
            if not p.exists():
                jobs.append((z, x, y, p))


def main() -> None:
    z0 = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    z1 = int(sys.argv[2]) if len(sys.argv) > 2 else 13
    seen, jobs = set(), []
    for z in range(z0, min(z1, 9) + 1):
        _collect_bbox(FULL_BBOX, z, seen, jobs)
    for z in range(max(z0, 10), min(z1, 11) + 1):
        _collect_bbox(CORE_BBOX, z, seen, jobs)
    for z in range(max(z0, 12), min(z1, 13) + 1):
        for lat, lon in HUBS:
            _collect_bbox((lat - 0.08, lon - 0.10, lat + 0.08, lon + 0.10), z, seen, jobs)
    print(f"tiles to download: {len(jobs)}")
    with ThreadPoolExecutor(max_workers=16) as ex:
        ok = sum(ex.map(fetch, jobs))
    print(f"downloaded {ok}/{len(jobs)}")


if __name__ == "__main__":
    main()
