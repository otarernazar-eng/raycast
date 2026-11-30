"""CLI entry point for SafeTrip Mangystau (`safetrip assess`, `safetrip ask`, `safetrip serve`)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from safetrip.assess import assess_trip
from safetrip.assistant import OfflineAssistant
from safetrip.data_loader import (
    DEFAULT_DATA_DIR,
    load_jsonl,
    load_mitigations,
    load_mitigations_by_code,
    load_places,
    write_jsonl,
)
from safetrip.geo import RoadGraph


def cmd_assess(args: argparse.Namespace) -> int:
    graph_path = Path(args.graph) if args.graph else DEFAULT_DATA_DIR / "geo" / "roads.geojson"
    kb_path = Path(args.kb) if args.kb else DEFAULT_DATA_DIR / "kb" / "places.jsonl"
    mit_path = Path(args.mitigations) if args.mitigations else DEFAULT_DATA_DIR / "mitigations.csv"

    graph = RoadGraph.from_geojson(graph_path)
    places = load_places(kb_path)
    mit_by_factor = load_mitigations(mit_path)
    mit_by_code = load_mitigations_by_code(mit_path)

    trips = load_jsonl(args.trips)
    results: List[Dict[str, Any]] = [
        assess_trip(t, graph, places=places, mit_by_factor=mit_by_factor, mit_by_code=mit_by_code)
        for t in trips
    ]
    write_jsonl(args.out, results)
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    graph_path = Path(args.graph) if args.graph else DEFAULT_DATA_DIR / "geo" / "roads.geojson"
    kb_path = Path(args.kb) if args.kb else DEFAULT_DATA_DIR / "kb" / "places.jsonl"

    graph = RoadGraph.from_geojson(graph_path)
    places = load_places(kb_path)

    trips_by_id: Dict[str, Dict[str, Any]] = {}
    if args.trips and Path(args.trips).exists():
        for t in load_jsonl(args.trips):
            if t.get("trip_id"):
                trips_by_id[str(t["trip_id"])] = t
    else:
        for default_trips in (DEFAULT_DATA_DIR / "trips_train.jsonl", DEFAULT_DATA_DIR / "trips_val.jsonl"):
            if default_trips.exists():
                for t in load_jsonl(default_trips):
                    if t.get("trip_id"):
                        trips_by_id[str(t["trip_id"])] = t

    assistant = OfflineAssistant(
        graph=graph,
        places=places,
        trips_by_id=trips_by_id,
        use_keyword_baseline=bool(args.baseline),
    )

    questions = load_jsonl(args.questions)
    answers: List[Dict[str, Any]] = [assistant.answer(q) for q in questions]
    write_jsonl(args.out, answers)
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("safetrip.web:app", host=args.host, port=args.port, reload=False)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="safetrip",
        description="SafeTrip Mangystau — Offline Route Risk Assessor & Trilingual Tourist Assistant",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_assess = sub.add_parser("assess", help="Assess trip risks from trips JSONL")
    p_assess.add_argument("--trips", required=True, help="Path to input trips JSONL")
    p_assess.add_argument("--graph", default=None, help="Path to roads GeoJSON (overrides default graph)")
    p_assess.add_argument("--kb", default=None, help="Path to places.jsonl")
    p_assess.add_argument("--mitigations", default=None, help="Path to mitigations.csv")
    p_assess.add_argument("--out", required=True, help="Path to output assess JSONL")
    p_assess.set_defaults(func=cmd_assess)

    p_ask = sub.add_parser("ask", help="Answer tourist questions offline (KK/RU/EN)")
    p_ask.add_argument("--questions", required=True, help="Path to input questions JSONL")
    p_ask.add_argument("--graph", default=None, help="Path to roads GeoJSON (overrides default graph)")
    p_ask.add_argument("--kb", default=None, help="Path to places.jsonl")
    p_ask.add_argument("--trips", default=None, help="Optional trips JSONL for trip context lookup")
    p_ask.add_argument("--baseline", action="store_true", help="Use simple keyword baseline (for evaluation)")
    p_ask.add_argument("--out", required=True, help="Path to output answers JSONL")
    p_ask.set_defaults(func=cmd_ask)

    p_serve = sub.add_parser("serve", help="Run offline web application")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.set_defaults(func=cmd_serve)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except FileNotFoundError as exc:  # includes DataNotFoundError: never fail silently
        print(f"safetrip: ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
