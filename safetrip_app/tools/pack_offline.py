"""Builds a reproducible offline archive of SafeTrip Mangystau and outputs its size + SHA-256 checksum."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_ZIP = ROOT / "out" / "safetrip_offline_bundle.zip"
INCLUDE_DIRS = ("data", "static", "web", "safetrip", "tests", "tools")
INCLUDE_FILES = ("main.py", "Dockerfile", "Makefile", "README.md", "requirements.txt", "pyproject.toml", "assess_val.jsonl", "answers_val.jsonl")


def build_bundle() -> tuple[Path, int, str]:
    OUT_ZIP.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for d in INCLUDE_DIRS:
            dp = ROOT / d
            if not dp.exists():
                continue
            for f in sorted(dp.rglob("*")):
                if (f.is_file() and "__pycache__" not in f.parts and "local" not in f.parts and not f.name.endswith(".pyc")
                        # 3D region data and tunnel binaries are fetched on each machine (third-party imagery
                        # is not redistributed); the jury bundle is for assess/ask and the web app.
                        and not ("3d" in f.parts and "places" in f.parts) and "bin" not in f.parts):
                    comp = zipfile.ZIP_STORED if f.suffix.lower() in (".onnx_data", ".jpg") else zipfile.ZIP_DEFLATED
                    zf.write(f, f.relative_to(ROOT).as_posix(), compress_type=comp)
        for fn in INCLUDE_FILES:
            fp = ROOT / fn
            if fp.exists():
                zf.write(fp, fp.relative_to(ROOT).as_posix())
    raw = OUT_ZIP.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    return OUT_ZIP, len(raw), sha


if __name__ == "__main__":
    path, size, sha = build_bundle()
    print(f"bundle: {path}")
    print(f"bytes:  {size}")
    print(f"sha256: {sha}")
