"""On-device mobile-ready Small Language Model (Gemma-3-270M-IT Q4 ONNX) — 100% offline.

Uses ONNX Runtime + HuggingFace tokenizers (CPU / Mobile NPU) with deterministic RAG & digit guardrails.
Zero network calls at runtime; falls back cleanly if model weights are absent.
"""

from __future__ import annotations

import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from safetrip.kb import DATA_DIR

MODEL_ID = "gemma-3-270m-it-q4"
DEFAULT_MODEL_DIR = DATA_DIR / "models" / "gemma-3-270m-q4"
REQUIRED_FILES = ("model_q4.onnx", "model_q4.onnx_data", "tokenizer.json")


class LocalSLM:
    """Offline autoregressive Gemma-3-270M Q4 ONNX engine with KV-cache and anti-hallucination guardrails."""

    MODEL_ID = MODEL_ID
    NUM_LAYERS = 18
    HEAD_DIM = 256

    def __init__(self, model_dir: Optional[Path] = None) -> None:
        self.model_dir = Path(model_dir) if model_dir else DEFAULT_MODEL_DIR
        self._load_lock = threading.Lock()
        self._gen_lock = threading.Lock()
        self._sess: Any = None
        self._tok: Any = None
        self._out_names: List[str] = []
        self._load_error: Optional[str] = None

    def available(self) -> bool:
        return all((self.model_dir / fn).exists() for fn in REQUIRED_FILES)

    def status(self) -> Dict[str, Any]:
        avail = self.available()
        size_mb = 0.0
        if self.model_dir.exists():
            size_mb = round(
                sum(
                    p.stat().st_size
                    for p in self.model_dir.iterdir()
                    if p.is_file() and not p.name.endswith(".part")
                ) / 1048576,
                1,
            )
        return {
            "available": avail,
            "loaded": self._sess is not None,
            "model_id": self.MODEL_ID,
            "name": "Gemma-3 270M Instruct (Q4 ONNX)",
            "runtime": "ONNX Runtime CPU / Mobile NPU",
            "size_mb": size_mb,
            "mobile_ready": True,
            "error": self._load_error,
        }

    def load(self) -> bool:
        if self._sess is not None and self._tok is not None:
            return True
        if not self.available():
            return False
        with self._load_lock:
            if self._sess is not None and self._tok is not None:
                return True
            try:
                import onnxruntime as ort
                from tokenizers import Tokenizer

                opts = ort.SessionOptions()
                opts.intra_op_num_threads = 4
                opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                sess = ort.InferenceSession(
                    str(self.model_dir / "model_q4.onnx"),
                    opts,
                    providers=["CPUExecutionProvider"],
                )
                tok = Tokenizer.from_file(str(self.model_dir / "tokenizer.json"))
                self._out_names = [o.name for o in sess.get_outputs()]
                self._tok = tok
                self._sess = sess
                self._load_error = None
                return True
            except Exception as exc:
                self._load_error = str(exc)
                return False

    def generate(
        self,
        prompt_user: str,
        max_new_tokens: int = 44,
        repetition_penalty: float = 1.18,
    ) -> Tuple[str, float, int]:
        if not self.load():
            return "", 0.0, 0

        import numpy as np

        def enc(txt: str) -> List[int]:
            return list(self._tok.encode(txt, add_special_tokens=False).ids)

        bos_id = self._tok.token_to_id("<bos>")
        sot_id = self._tok.token_to_id("<start_of_turn>")
        eot_id = self._tok.token_to_id("<end_of_turn>")
        eos_id = self._tok.token_to_id("<eos>")
        bos_id = 2 if bos_id is None else bos_id
        sot_id = 105 if sot_id is None else sot_id
        eot_id = 106 if eot_id is None else eot_id
        eos_id = 1 if eos_id is None else eos_id
        stop_ids = {eos_id, eot_id}

        prompt_ids = (
            [bos_id, sot_id]
            + enc("user\n" + prompt_user.strip())
            + [eot_id]
            + enc("\n")
            + [sot_id]
            + enc("model\n")
        )
        cur_ids = np.array([prompt_ids], dtype=np.int64)
        total_len = len(prompt_ids)
        past_kv: Dict[str, Any] = {
            f"past_key_values.{i}.{kv}": np.zeros((1, 1, 0, self.HEAD_DIM), dtype=np.float32)
            for i in range(self.NUM_LAYERS)
            for kv in ("key", "value")
        }

        gen_ids: List[int] = []
        t0 = time.perf_counter()
        with self._gen_lock:
            for _ in range(max_new_tokens):
                feeds: Dict[str, Any] = {
                    "input_ids": cur_ids,
                    "attention_mask": np.ones((1, total_len), dtype=np.int64),
                }
                feeds.update(past_kv)
                outs = self._sess.run(self._out_names, feeds)
                out_map = dict(zip(self._out_names, outs))

                logits = np.array(out_map["logits"][0, -1, :], dtype=np.float32, copy=True)
                for prev_id in set(gen_ids):
                    if logits[prev_id] > 0:
                        logits[prev_id] /= repetition_penalty
                    else:
                        logits[prev_id] *= repetition_penalty

                next_id = int(np.argmax(logits))
                if next_id in stop_ids:
                    break
                gen_ids.append(next_id)

                partial = self._tok.decode(gen_ids, skip_special_tokens=True)
                if "\n\n" in partial:
                    break

                past_kv = {
                    f"past_key_values.{i}.{kv}": out_map[f"present.{i}.{kv}"]
                    for i in range(self.NUM_LAYERS)
                    for kv in ("key", "value")
                }
                cur_ids = np.array([[next_id]], dtype=np.int64)
                total_len += 1

        latency_ms = (time.perf_counter() - t0) * 1000.0
        decoded = self._tok.decode(gen_ids, skip_special_tokens=True).split("\n\n")[0].strip()
        return decoded, latency_ms, len(gen_ids)

    def grounded_commentary(self, question: str, verified_answer: str, lang: str) -> Dict[str, Any]:
        prompts = {
            "ru": f"Перескажи кратко в одном предложении без скобок и кавычек:\n{verified_answer}",
            "kk": f"Осы ақпаратты бір қысқа сөйлеммен түйіндеп бер:\n{verified_answer}",
            "en": f"Summarize briefly in one clean sentence without quotes:\n{verified_answer}",
        }
        prompt = prompts.get(lang, prompts["ru"])
        # 40 tokens cut a Cyrillic sentence before its full stop, and the strict filter then dropped every tip.
        raw_text, latency_ms, n_tok = self.generate(prompt, max_new_tokens=72)
        allowed_nums = set(re.findall(r"\d+", verified_answer + " " + question))
        tip = pick_tip(raw_text, allowed_nums)

        return {
            "used": bool(tip),
            "model": self.MODEL_ID,
            "latency_ms": round(latency_ms, 1),
            "tokens": n_tok,
            "tip": tip,
        }


BAD_PREFIXES = ("здравствуй", "привет", "текст из базы", "мәтін", "дерек", "fact:", "of course", "here is", "sure,")


def _clean_segment(seg: str) -> str:
    cleaned = re.sub(r"^[\-\*\•\#\s]+", "", seg).replace("**", "").strip()
    cleaned = re.sub(r"^(Совет|Кеңес|Reminder|Tip|Summary)\s*:\s*", "", cleaned, flags=re.I).strip()
    return re.sub(r"\s{2,}", " ", cleaned)


def _acceptable(cleaned: str, allowed_nums: set) -> bool:
    low = cleaned.lower()
    if len(cleaned) < 12 or len(cleaned.split()) < 3:
        return False
    if any(low.startswith(bp) for bp in BAD_PREFIXES):
        return False
    if any(ch in cleaned for ch in ("`", "<", ">", "{", "}", '"', "«", "»")):
        return False
    return set(re.findall(r"\d+", cleaned)).issubset(allowed_nums)


def pick_tip(raw_text: str, allowed_nums: set) -> str:
    """One clean, grounded sentence from the model output, or "".

    A complete sentence (ends with . ! ?) wins. If generation stopped mid-sentence (token limit), the text is cut
    back to the last comma / dash / colon so no dangling number without its unit is shown, and a full stop is added.
    Numbers must all come from the verified answer or the question; quotes and markup are rejected.
    """
    raw = re.sub(r"^(Совет|Кеңес|Reminder|Tip|Summary)\s*:\s*", "", (raw_text or "").strip(), flags=re.I)
    if not raw:
        return ""
    segs = [_clean_segment(x) for x in re.split(r"(?<=[.!?])\s+|\n+", raw)]
    for cleaned in segs:
        if cleaned and cleaned[-1] in ".!?" and _acceptable(cleaned, allowed_nums):
            return cleaned if len(cleaned) <= 200 else cleaned[:197].rstrip() + "…"
    for cleaned in segs:
        if not cleaned or cleaned[-1] in ".!?":
            continue
        cut = max(cleaned.rfind(", "), cleaned.rfind(" - "), cleaned.rfind(" — "), cleaned.rfind(": "))
        if cut <= 0:
            continue
        cand = cleaned[:cut].rstrip(" ,-—:") + "."
        if _acceptable(cand, allowed_nums):
            return cand if len(cand) <= 200 else cand[:197].rstrip() + "…"
    return ""


_SLM_SINGLETON: Optional[LocalSLM] = None
_SLM_LOCK = threading.Lock()


def get_local_slm() -> LocalSLM:
    global _SLM_SINGLETON
    with _SLM_LOCK:
        if _SLM_SINGLETON is None:
            _SLM_SINGLETON = LocalSLM()
    return _SLM_SINGLETON
