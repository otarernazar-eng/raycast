"""Reproducible metrics on the validation sets (section 10 of the brief). Writes out/metrics.json.

    python tools/evaluate.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from safetrip.assess import Mitigations, assess_trip  # noqa: E402
from safetrip.cli import read_jsonl, write_jsonl  # noqa: E402
from safetrip.geo import Graph  # noqa: E402
from safetrip.kb import KnowledgeBase  # noqa: E402
from safetrip.qa import Assistant, BaselineAssistant  # noqa: E402

DATA = ROOT / "data"
OUT = ROOT / "out"
LEVELS = ["red", "yellow", "green"]


def f1(tp: int, fp: int, fn: int) -> float:
    return 0.0 if tp == 0 else 2 * tp / (2 * tp + fp + fn)


def micro_f1(pred: set, gold: set) -> dict:
    tp, fp, fn = len(pred & gold), len(pred - gold), len(gold - pred)
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    return {"f1": round(f1(tp, fp, fn), 4), "precision": round(p, 4), "recall": round(r, 4), "tp": tp, "fp": fp, "fn": fn}


def eval_assess() -> dict:
    graph = Graph.load(DATA / "geo" / "test_graph.geojson")
    kb, mits = KnowledgeBase.load(), Mitigations.load()
    trips_path = DATA / "trips_val.jsonl" if (DATA / "trips_val.jsonl").exists() else DATA / "trips_val_synth.jsonl"
    trips = read_jsonl(trips_path)
    gold = {g["trip_id"]: g for g in read_jsonl(DATA / "val_expected.jsonl")}
    t0 = time.perf_counter()
    preds = [assess_trip(t, graph, kb, mits) for t in trips]
    elapsed = time.perf_counter() - t0
    write_jsonl(OUT / "assess_val.jsonl", preds)
    write_jsonl(ROOT / "assess_val.jsonl", preds)

    ok_ids = [t["trip_id"] for t in trips if gold[t["trip_id"]]["status"] == "ok"]
    by_id = {p["trip_id"]: p for p in preds}
    f1s = []
    per_level = {}
    for lv in LEVELS:
        tp = sum(1 for i in ok_ids if by_id[i]["risk"] == lv and gold[i]["risk"] == lv)
        fp = sum(1 for i in ok_ids if by_id[i]["risk"] == lv and gold[i]["risk"] != lv)
        fn = sum(1 for i in ok_ids if by_id[i]["risk"] != lv and gold[i]["risk"] == lv)
        per_level[lv] = round(f1(tp, fp, fn), 4)
        f1s.append(f1(tp, fp, fn))
    red_gold = [i for i in ok_ids if gold[i]["risk"] == "red"]
    red_neg = [i for i in ok_ids if gold[i]["risk"] != "red"]
    recall_red = sum(1 for i in red_gold if by_id[i]["risk"] == "red") / max(1, len(red_gold))
    fpr_red = sum(1 for i in red_neg if by_id[i]["risk"] == "red") / max(1, len(red_neg))

    pf, gf, pm, gm = set(), set(), set(), set()
    for i in ok_ids:
        for f in by_id[i]["factors"]:
            pf.add((i, f["code"], f["segment"], f["day"]))
        for f in gold[i]["factors"]:
            gf.add((i, f["code"], f["segment"], f["day"]))
        for m in by_id[i]["mitigations"]:
            pm.add((i, m["code"], m.get("param")))
        for m in gold[i]["mitigations"]:
            gm.add((i, m["code"], m.get("param")))
    insufficient_ok = all(by_id[i]["status"] == "insufficient_data" and by_id[i]["risk"] is None
                          for i in gold if gold[i]["status"] == "insufficient_data")
    wrong = [i for i in ok_ids if by_id[i]["risk"] != gold[i]["risk"]]
    return {
        "trips": len(trips), "macro_f1_levels": round(sum(f1s) / 3, 4), "f1_per_level": per_level,
        "factors_micro": micro_f1(pf, gf), "mitigations_micro": micro_f1(pm, gm),
        "recall_red": round(recall_red, 4), "fpr_red": round(fpr_red, 4),
        "insufficient_data_ok": insufficient_ok, "level_mismatches": wrong,
        "seconds_total": round(elapsed, 4), "seconds_per_trip": round(elapsed / len(trips), 5),
    }


STARTS = {"ru": ("Да", "Нет"), "kk": ("Иә", "Жоқ"), "en": ("Yes", "No")}


def score_answer(ans: dict, g: dict) -> int:
    """+1 correct, 0 missed-but-honest abstention, -2 invented / wrong / refuted claim."""
    if g["abstained"]:
        return 1 if ans["abstained"] else -2
    if ans["abstained"]:
        return 0
    if g["cite"] not in ans["citations"]:
        return -2
    if "arrival" in g:
        yes, no = STARTS[g["lang"]]
        starts = ans["answer"].startswith(yes if g["yes"] else no)
        return 1 if starts and g["arrival"] in ans["answer"] else -2
    if "km" in g and str(g["km"]) not in ans["answer"]:
        return -2
    return 1


def _run_qa_model(model, qs: list, gold: dict) -> dict:
    t0 = time.perf_counter()
    answers = []
    for q in qs:
        a = model.ask(q)
        a.pop("calc", None)
        answers.append(a)
    elapsed = time.perf_counter() - t0
    per_lang: dict = {}
    bad = []
    for a in answers:
        g = gold[a["qid"]]
        s = score_answer(a, g)
        d = per_lang.setdefault(g["lang"], {"n": 0, "sum": 0, "correct": 0, "abstained_miss": 0, "invented": 0})
        d["n"] += 1
        d["sum"] += s
        d["correct"] += s == 1
        d["abstained_miss"] += s == 0
        d["invented"] += s == -2
        if s != 1:
            bad.append({"qid": a["qid"], "score": s, "answer": a["answer"][:100]})
    for d in per_lang.values():
        d["mean_score"] = round(d["sum"] / d["n"], 3)
    return {
        "questions": len(qs),
        "total_score": sum(d["sum"] for d in per_lang.values()),
        "accuracy": round(sum(d["correct"] for d in per_lang.values()) / max(1, len(qs)), 4),
        "per_lang": per_lang,
        "failures_count": len(bad),
        "failures": bad[:10],
        "seconds_per_question": round(elapsed / max(1, len(qs)), 5),
        "answers": answers,
    }


def eval_qa() -> dict:
    graph = Graph.load(DATA / "geo" / "roads.geojson")
    kb = KnowledgeBase.load()
    trips = Assistant.load_trips(DATA / "trips_demo.jsonl")
    hybrid = Assistant(graph, kb, trips)
    baseline = BaselineAssistant(graph, kb, trips)
    qs = read_jsonl(DATA / "qa_val.jsonl")
    gold = {g["qid"]: g for g in read_jsonl(DATA / "qa_val_gold.jsonl")}

    h_res = _run_qa_model(hybrid, qs, gold)
    answers = h_res.pop("answers")
    write_jsonl(OUT / "answers_val.jsonl", answers)
    write_jsonl(ROOT / "answers_val.jsonl", answers)

    b_res = _run_qa_model(baseline, qs, gold)
    b_res.pop("answers", None)
    b_res.pop("failures", None)

    return {"hybrid": h_res, "baseline": b_res, "gain_over_baseline_points": h_res["total_score"] - b_res["total_score"]}


def size_bytes() -> int:
    return sum(p.stat().st_size for p in DATA.rglob("*") if p.is_file() and "local" not in p.parts) + sum(
        p.stat().st_size for p in (ROOT / "static").rglob("*") if p.is_file())


def main() -> None:
    OUT.mkdir(exist_ok=True)
    m = {"assess": eval_assess(), "ask": eval_qa(), "package_bytes": size_bytes()}
    (OUT / "metrics.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(m, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
