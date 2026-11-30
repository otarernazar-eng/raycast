"""Reproducible evaluation script computing all Section 10 metrics + baseline comparison."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

import jsonschema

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

ROOT = Path(__file__).resolve().parent.parent


def compute_f1_sets(gold: Set[Tuple], pred: Set[Tuple]) -> Dict[str, float]:
    tp = len(gold & pred)
    fp = len(pred - gold)
    fn = len(gold - pred)
    prec = tp / (tp + fp) if (tp + fp) else 1.0
    rec = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return {"precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4), "tp": tp, "fp": fp, "fn": fn}


def compute_macro_f1(y_true: List[str], y_pred: List[str], labels: List[str]) -> float:
    f1s: List[float] = []
    for lbl in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == lbl and p == lbl)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != lbl and p == lbl)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == lbl and p != lbl)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
        f1s.append(f1)
    return round(sum(f1s) / len(labels), 4)


def score_qa(questions: List[Dict[str, Any]], answers: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Score answers on Section 10 scale (+1 correct, 0 wrong abstention/incomplete, -2 hallucinated/wrong citation)."""
    by_lang: Dict[str, Dict[str, Any]] = {l: {"n": 0, "plus1": 0, "zero": 0, "minus2": 0, "score_sum": 0} for l in ("kk", "ru", "en")}
    for q, a in zip(questions, answers):
        lang = q["lang"]
        st = by_lang[lang]
        st["n"] += 1
        exp_abs = bool(q["expected_abstained"])
        exp_cit = q.get("expected_citation")
        got_abs = bool(a["abstained"])
        got_cits = a.get("citations") or []

        if exp_abs:
            if got_abs and not got_cits:
                st["plus1"] += 1
                st["score_sum"] += 1
            else:
                # Answered when should have abstained -> hallucination penalty (-2)
                st["minus2"] += 1
                st["score_sum"] -= 2
        else:
            if got_abs:
                # Missed answerable question -> 0 (not hallucinated)
                st["zero"] += 1
            elif exp_cit and exp_cit in got_cits:
                st["plus1"] += 1
                st["score_sum"] += 1
            else:
                # Wrong citation/entity -> -2
                st["minus2"] += 1
                st["score_sum"] -= 2

    for lang, st in by_lang.items():
        st["accuracy"] = round(st["plus1"] / max(1, st["n"]), 4)
        st["avg_score"] = round(st["score_sum"] / max(1, st["n"]), 4)
    total_n = sum(s["n"] for s in by_lang.values())
    total_p1 = sum(s["plus1"] for s in by_lang.values())
    total_m2 = sum(s["minus2"] for s in by_lang.values())
    return {
        "by_lang": by_lang,
        "overall_accuracy": round(total_p1 / max(1, total_n), 4),
        "hallucinations_minus2": total_m2,
    }


def dir_size_bytes(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def main() -> None:
    graph = RoadGraph.from_geojson(DEFAULT_DATA_DIR / "geo" / "roads.geojson")
    places = load_places(DEFAULT_DATA_DIR / "kb" / "places.jsonl")
    mit_f = load_mitigations(DEFAULT_DATA_DIR / "mitigations.csv")
    mit_c = load_mitigations_by_code(DEFAULT_DATA_DIR / "mitigations.csv")

    # 1. Assess validation trips
    val_trips = load_jsonl(DEFAULT_DATA_DIR / "trips_val.jsonl")
    t0 = time.perf_counter()
    assess_preds = [assess_trip(t, graph, places=places, mit_by_factor=mit_f, mit_by_code=mit_c) for t in val_trips]
    assess_sec = time.perf_counter() - t0
    write_jsonl(ROOT / "assess_val.jsonl", assess_preds)

    # Schema check
    assess_schema = json.loads((DEFAULT_DATA_DIR / "schemas" / "assess_out.schema.json").read_text(encoding="utf-8"))
    for rec in assess_preds:
        jsonschema.validate(rec, assess_schema)

    y_true = [t["expected_risk"] for t in val_trips]
    y_pred = [p["risk"] for p in assess_preds]
    macro_f1 = compute_macro_f1(y_true, y_pred, ["red", "yellow", "green"])

    red_tp = sum(1 for t, p in zip(y_true, y_pred) if t == "red" and p == "red")
    red_fn = sum(1 for t, p in zip(y_true, y_pred) if t == "red" and p != "red")
    red_fp = sum(1 for t, p in zip(y_true, y_pred) if t != "red" and p == "red")
    red_tn = sum(1 for t, p in zip(y_true, y_pred) if t != "red" and p != "red")
    recall_red = round(red_tp / max(1, red_tp + red_fn), 4)
    fpr_red = round(red_fp / max(1, red_fp + red_tn), 4)

    gold_factors = {(t["trip_id"], f["code"], f["segment"], f["day"]) for t in val_trips for f in t["expected_factors"]}
    pred_factors = {(p["trip_id"], f["code"], f["segment"], f["day"]) for p in assess_preds for f in p["factors"]}
    factor_metrics = compute_f1_sets(gold_factors, pred_factors)

    gold_mits = {(t["trip_id"], m["code"], m.get("segment", "")) for t in val_trips for m in t["expected_mitigations"]}
    pred_mits = {(p["trip_id"], m["code"], m.get("segment", "")) for p in assess_preds for m in p["mitigations"]}
    mit_metrics = compute_f1_sets(gold_mits, pred_mits)

    # 2. Ask validation questions (Hybrid vs Keyword Baseline)
    val_qs = load_jsonl(DEFAULT_DATA_DIR / "qa_val.jsonl")
    trips_by_id = {t["trip_id"]: t for t in load_jsonl(DEFAULT_DATA_DIR / "trips_train.jsonl") + val_trips}

    hybrid_assistant = OfflineAssistant(graph, places, trips_by_id=trips_by_id, use_keyword_baseline=False)
    t1 = time.perf_counter()
    hybrid_answers = [hybrid_assistant.answer(q) for q in val_qs]
    ask_sec = time.perf_counter() - t1
    write_jsonl(ROOT / "answers_val.jsonl", hybrid_answers)

    ask_schema = json.loads((DEFAULT_DATA_DIR / "schemas" / "ask_out.schema.json").read_text(encoding="utf-8"))
    for rec in hybrid_answers:
        jsonschema.validate(rec, ask_schema)

    base_assistant = OfflineAssistant(graph, places, trips_by_id=trips_by_id, use_keyword_baseline=True)
    base_answers = [base_assistant.answer(q) for q in val_qs]

    qa_hybrid = score_qa(val_qs, hybrid_answers)
    qa_baseline = score_qa(val_qs, base_answers)

    data_bytes = dir_size_bytes(DEFAULT_DATA_DIR)

    report = {
        "assess_val": {
            "n_trips": len(val_trips),
            "macro_f1_levels": macro_f1,
            "recall_red": recall_red,
            "fpr_red": fpr_red,
            "micro_f1_factors": factor_metrics["f1"],
            "micro_f1_mitigations": mit_metrics["f1"],
            "avg_sec_per_trip": round(assess_sec / max(1, len(val_trips)), 5),
        },
        "ask_val_hybrid": {
            **qa_hybrid,
            "avg_sec_per_question": round(ask_sec / max(1, len(val_qs)), 5),
        },
        "ask_val_keyword_baseline": qa_baseline,
        "offline_package_bytes": data_bytes,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
