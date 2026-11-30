"""Command line: safetrip assess|ask — fully offline, one result per input ID."""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path
from typing import Any, Dict, Iterable, List

from safetrip.assess import Mitigations, assess_trip
from safetrip.geo import Graph
from safetrip.kb import DATA_DIR, KnowledgeBase
from safetrip.qa import Assistant

DEFAULT_GRAPH = DATA_DIR / "geo" / "roads.geojson"


def read_jsonl(path: str | Path) -> List[Dict[str, Any]]:
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def write_jsonl(path: str | Path, rows: Iterable[Dict[str, Any]]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def cmd_assess(args: argparse.Namespace) -> int:
    graph = Graph.load(args.graph or DEFAULT_GRAPH)
    kb = KnowledgeBase.load(args.kb)
    mits = Mitigations.load(args.mitigations)
    out = []
    for trip in read_jsonl(args.trips):
        try:
            out.append(assess_trip(trip, graph, kb, mits))
        except Exception as exc:  # one broken record must not stop the batch
            traceback.print_exc(file=sys.stderr)
            out.append({"trip_id": trip.get("trip_id"), "status": "error", "risk": None, "error": str(exc)})
    write_jsonl(args.out, out)
    print(f"assess: {len(out)} trips -> {args.out}")
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    graph = Graph.load(args.graph or DEFAULT_GRAPH)
    kb = KnowledgeBase.load(args.kb)
    trip_files = [Path(p) for p in (args.trips or [])] or sorted((DATA_DIR).glob("trips_*.jsonl"))
    assistant = Assistant(graph, kb, Assistant.load_trips(*trip_files), use_slm=getattr(args, "slm", False))
    out = []
    for q in read_jsonl(args.questions):
        try:
            res = assistant.ask(q)
            res.pop("calc", None)
            out.append(res)
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            out.append({"qid": q.get("qid"), "answer": "", "citations": [], "abstained": True, "error": str(exc)})
    write_jsonl(args.out, out)
    print(f"ask: {len(out)} questions -> {args.out}")
    return 0


def main(argv: List[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="safetrip", description="SafeTrip Mangystau (offline)")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("assess", help="assess trips")
    a.add_argument("--trips", required=True)
    a.add_argument("--graph")
    a.add_argument("--kb")
    a.add_argument("--mitigations")
    a.add_argument("--out", required=True)
    a.set_defaults(func=cmd_assess)

    k = sub.add_parser("ask", help="answer questions")
    k.add_argument("--questions", required=True)
    k.add_argument("--graph")
    k.add_argument("--kb")
    k.add_argument("--trips", nargs="*")
    k.add_argument("--slm", action="store_true", help="enable local on-device Q4 SLM commentary")
    k.add_argument("--out", required=True)
    k.set_defaults(func=cmd_ask)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
