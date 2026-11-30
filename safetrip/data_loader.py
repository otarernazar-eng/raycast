"""Loaders for KB (places.jsonl), mitigations.csv, trips, QA, and GeoJSON layers."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"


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
    if not p.exists():
        return {}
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
    if not p.exists():
        return by_factor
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
    if not p.exists():
        return by_code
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
