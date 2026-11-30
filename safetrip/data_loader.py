"""Loaders for KB (places.jsonl), mitigations.csv, trips, QA, and GeoJSON layers."""

from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ENV_DATA_DIR = "SAFETRIP_DATA_DIR"
_MARKER = Path("kb") / "places.jsonl"


class DataNotFoundError(FileNotFoundError):
    """Raised when a required data file (knowledge base, mitigations, ...) is missing."""


def _data_dir_candidates() -> List[Path]:
    cands: List[Path] = []
    env = os.environ.get(ENV_DATA_DIR, "").strip()
    if env:
        cands.append(Path(env).expanduser())
    cands.append(Path.cwd() / "data")
    cands.append(Path(__file__).resolve().parent.parent / "data")
    return cands


def resolve_data_dir() -> Path:
    """Find the data directory: $SAFETRIP_DATA_DIR, then ./data (cwd), then next to the package.

    The first candidate that contains kb/places.jsonl wins. If none does, a warning is printed
    to stderr and the package-adjacent path is returned (the loaders then fail loudly).
    """
    cands = _data_dir_candidates()
    for c in cands:
        if (c / _MARKER).is_file():
            return c
    print(
        "safetrip: WARNING: data directory not found (looked in: "
        + ", ".join(str(c) for c in cands)
        + f"). Set {ENV_DATA_DIR} to the folder that contains kb/places.jsonl.",
        file=sys.stderr,
    )
    return cands[-1]


DEFAULT_DATA_DIR = resolve_data_dir()


def require_file(path: Path, what: str) -> Path:
    if not path.is_file():
        raise DataNotFoundError(
            f"{what} not found: {path}. Set {ENV_DATA_DIR} to the data directory "
            f"(the one containing kb/places.jsonl) or pass an explicit path."
        )
    return path


def load_jsonl(path: str | Path) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    with Path(path).open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            records.append(json.loads(line))
    return records


def write_jsonl(path: str | Path, records: List[Dict[str, Any]]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def load_places(path: Optional[str | Path] = None) -> Dict[str, Dict[str, Any]]:
    p = Path(path) if path else DEFAULT_DATA_DIR / "kb" / "places.jsonl"
    require_file(p, "knowledge base (places.jsonl)")
    places: Dict[str, Dict[str, Any]] = {}
    for rec in load_jsonl(p):
        pid = str(rec.get("id") or "")
        if pid:
            places[pid] = rec
    return places


def load_mitigations(path: Optional[str | Path] = None) -> Dict[str, List[Dict[str, Any]]]:
    """Load mitigations.csv indexed by factor_code."""
    p = Path(path) if path else DEFAULT_DATA_DIR / "mitigations.csv"
    by_factor: Dict[str, List[Dict[str, Any]]] = {}
    require_file(p, "mitigations.csv")
    with p.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            factor = (row.get("factor_code") or "").strip()
            if factor:
                by_factor.setdefault(factor, []).append(row)
    return by_factor


def load_mitigations_by_code(path: Optional[str | Path] = None) -> Dict[str, Dict[str, Any]]:
    p = Path(path) if path else DEFAULT_DATA_DIR / "mitigations.csv"
    by_code: Dict[str, Dict[str, Any]] = {}
    require_file(p, "mitigations.csv")
    with p.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            code = (row.get("code") or "").strip()
            if code:
                by_code[code] = row
    return by_code


def load_geojson(path: str | Path) -> Dict[str, Any]:
    p = Path(path)
    if not p.exists():
        return {"type": "FeatureCollection", "features": []}
    return json.loads(p.read_text(encoding="utf-8"))
