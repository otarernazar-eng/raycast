"""Build downloadable offline data bundle and compute SHA-256 checksum for SUBMISSION.md."""

from __future__ import annotations

import hashlib
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DIST_DIR = ROOT / "dist"
BUNDLE_PATH = DIST_DIR / "safetrip_offline_bundle.tar.gz"


def main() -> None:
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    with tarfile.open(BUNDLE_PATH, "w:gz") as tar:
        tar.add(DATA_DIR, arcname="data")

    unpacked_bytes = sum(p.stat().st_size for p in DATA_DIR.rglob("*") if p.is_file())
    packed_bytes = BUNDLE_PATH.stat().st_size
    sha256 = hashlib.sha256(BUNDLE_PATH.read_bytes()).hexdigest()

    print(f"Bundle created: {BUNDLE_PATH}")
    print(f"Unpacked size:  {unpacked_bytes:,} bytes (limit: 4,000,000,000 bytes)")
    print(f"Archive size:   {packed_bytes:,} bytes")
    print(f"SHA-256:        {sha256}")


if __name__ == "__main__":
    main()
