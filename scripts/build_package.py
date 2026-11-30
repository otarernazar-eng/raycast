"""Build the offline data bundle and print its size + SHA-256 for SUBMISSION.md.

The build is deterministic: files are added in sorted order, text files are normalised to LF,
mtime/uid/gid/uname/gname are fixed and the gzip header carries mtime=0. The same ``data/`` tree
therefore gives the same SHA-256 on any machine.

Usage:  python scripts/build_package.py [--out PATH]
NOTE: the default output overwrites dist/safetrip_offline_bundle.tar.gz, so the SHA-256 in
SUBMISSION.md must be updated after every rebuild.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DIST_DIR = ROOT / "dist"
BUNDLE_PATH = DIST_DIR / "safetrip_offline_bundle.tar.gz"
TEXT_SUFFIXES = {".json", ".jsonl", ".geojson", ".csv", ".md", ".txt"}


def _payload(path: Path) -> bytes:
    raw = path.read_bytes()
    if path.suffix.lower() in TEXT_SUFFIXES:
        raw = raw.replace(b"\r\n", b"\n")
    return raw


def build(out: Path) -> tuple[int, int]:
    out.parent.mkdir(parents=True, exist_ok=True)
    unpacked = 0
    with out.open("wb") as raw_f, gzip.GzipFile(filename="", mode="wb", fileobj=raw_f, mtime=0, compresslevel=9) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for p in sorted(DATA_DIR.rglob("*")):
                rel = ("data/" + p.relative_to(DATA_DIR).as_posix())
                info = tarfile.TarInfo(rel)
                info.mtime = 0
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                if p.is_dir():
                    info.type = tarfile.DIRTYPE
                    info.mode = 0o755
                    tar.addfile(info)
                elif p.is_file():
                    data = _payload(p)
                    info.size = len(data)
                    info.mode = 0o644
                    unpacked += len(data)
                    tar.addfile(info, io.BytesIO(data))
    return unpacked, out.stat().st_size


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(BUNDLE_PATH))
    out = Path(ap.parse_args().out)
    unpacked_bytes, packed_bytes = build(out)
    sha256 = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"Bundle created: {out}")
    print(f"Unpacked size:  {unpacked_bytes:,} bytes (limit: 4,000,000,000 bytes)")
    print(f"Archive size:   {packed_bytes:,} bytes")
    print(f"SHA-256:        {sha256}")


if __name__ == "__main__":
    main()
