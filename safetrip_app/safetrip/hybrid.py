"""Offline hybrid retrieval (Okapi BM25 + Character N-gram TF-IDF cosine) with zero network dependencies."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Dict, List, Optional, Tuple

from safetrip.kb import skeleton, translit


def _word_tokens(text: str) -> List[str]:
    raw = re.findall(r"[\w]+", text.lower())
    out: List[str] = []
    for w in raw:
        out.append(w)
        tr = translit(w)
        if tr and tr != w:
            out.append(tr)
        sk = skeleton(w)
        if sk and len(sk) >= 2:
            out.append(sk)
    return out


def _char_ngrams(text: str, n_range: Tuple[int, int] = (3, 5)) -> Counter[str]:
    norm = re.sub(r"[^a-z0-9]+", " ", translit(text)).strip()
    if not norm:
        return Counter()
    padded = f" {norm} "
    counts: Counter[str] = Counter()
    for n in range(n_range[0], n_range[1] + 1):
        if len(padded) < n:
            continue
        for i in range(len(padded) - n + 1):
            counts[padded[i:i + n]] += 1
    return counts


class BM25Index:
    """Okapi BM25 over word + translit + consonant-skeleton tokens."""

    def __init__(self, docs: List[Tuple[str, str]], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.doc_ids = [doc_id for doc_id, _ in docs]
        self.doc_tf: List[Counter[str]] = []
        self.doc_len: List[int] = []
        df: Counter[str] = Counter()
        for _, text in docs:
            toks = _word_tokens(text)
            tf = Counter(toks)
            self.doc_tf.append(tf)
            self.doc_len.append(len(toks))
            for term in tf:
                df[term] += 1
        n_docs = max(1, len(docs))
        self.avgdl = sum(self.doc_len) / n_docs if self.doc_len else 1.0
        self.idf: Dict[str, float] = {
            term: math.log(1.0 + (n_docs - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def query(self, text: str) -> List[Tuple[str, float]]:
        q_toks = _word_tokens(text)
        if not q_toks:
            return []
        scores: List[Tuple[str, float]] = []
        for idx, doc_id in enumerate(self.doc_ids):
            tf = self.doc_tf[idx]
            dl = self.doc_len[idx] or 1
            s = 0.0
            for term in q_toks:
                if term not in tf:
                    continue
                f = tf[term]
                idf = self.idf.get(term, 0.0)
                denom = f + self.k1 * (1.0 - self.b + self.b * (dl / self.avgdl))
                s += idf * (f * (self.k1 + 1.0)) / denom
            if s > 0:
                scores.append((doc_id, s))
        scores.sort(key=lambda x: -x[1])
        return scores


class CharNgramIndex:
    """Character 3-5-gram TF-IDF cosine similarity for typo/suffix/translit resilience."""

    def __init__(self, docs: List[Tuple[str, str]]) -> None:
        self.doc_ids = [doc_id for doc_id, _ in docs]
        raw_tfs: List[Counter[str]] = [_char_ngrams(text) for _, text in docs]
        df: Counter[str] = Counter()
        for tf in raw_tfs:
            for gram in tf:
                df[gram] += 1
        n_docs = max(1, len(docs))
        self.idf: Dict[str, float] = {
            gram: math.log((1.0 + n_docs) / (1.0 + freq)) + 1.0
            for gram, freq in df.items()
        }
        self.vecs: List[Dict[str, float]] = []
        for tf in raw_tfs:
            vec: Dict[str, float] = {g: (1.0 + math.log(c)) * self.idf[g] for g, c in tf.items()}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self.vecs.append({g: v / norm for g, v in vec.items()})

    def query(self, text: str) -> List[Tuple[str, float]]:
        q_tf = _char_ngrams(text)
        if not q_tf:
            return []
        q_vec: Dict[str, float] = {
            g: (1.0 + math.log(c)) * self.idf[g]
            for g, c in q_tf.items()
            if g in self.idf
        }
        norm = math.sqrt(sum(v * v for v in q_vec.values()))
        if norm == 0:
            return []
        q_vec = {g: v / norm for g, v in q_vec.items()}
        out: List[Tuple[str, float]] = []
        for doc_id, dvec in zip(self.doc_ids, self.vecs):
            dot = sum(val * dvec[g] for g, val in q_vec.items() if g in dvec)
            if dot > 0:
                out.append((doc_id, dot))
        out.sort(key=lambda x: -x[1])
        return out


INTENT_EXEMPLARS: Dict[str, List[str]] = {
    "sunset": [
        "успею ли до заката до темноты күн батқанға дейін үлгеремін бе",
        "will I make it before sunset before dark sunset time",
    ],
    "fuel": [
        "где ближайшая заправка азс бензин жанармай құю бекеті жқс",
        "where is the nearest gas station petrol fuel refuel",
    ],
    "route_info": [
        "какой маршрут до сколько км ехать как добраться безопасно ли ехать одному",
        "қай жолмен барамыз неше км жол жалғыз баруға бола ма",
        "which route how many km how to get to is it safe to drive alone",
    ],
    "water": [
        "где ближайшая вода родник колодец пресная вода ауыз су бұлақ құдық",
        "where is nearest drinking water spring well",
    ],
    "medical": [
        "где ближайшая больница скорая медпункт аурухана жедел жәрдем дәрігер",
        "where is nearest hospital clinic medical post doctor",
    ],
    "hours": [
        "часы работы режим работы когда открыт во сколько открыт жұмыс уақыты қашан ашық",
        "opening hours working hours opening time what time does it open",
    ],
    "phone": [
        "какой телефон контакт номер экстренный телефон нөмірі байланыс",
        "what is the phone number emergency contact call",
    ],
    "price": [
        "цена стоимость сколько стоит билет вход билет бағасы қанша тұрады",
        "price ticket cost fee how much is a ticket",
    ],
    "rules": [
        "правила посещения что нельзя как вести себя одежда платок ереже қағида тәртіп",
        "visiting rules etiquette allowed behave dress code modest clothing",
    ],
    "description": [
        "расскажи про что такое что за место описание туралы айтып бер деген не",
        "tell me about what is describe info",
    ],
}


class HybridRetriever:
    """Combines Okapi BM25 + character n-gram TF-IDF over KB places and multilingual intent exemplars."""

    def __init__(self, places: List[Dict]) -> None:
        place_docs: List[Tuple[str, str]] = []
        for p in places:
            names = [a for lst in (p.get("names") or {}).values() for a in lst] + list(p.get("aliases") or [])
            descs = [v.get("text", "") for v in ((p.get("fields") or {}).get("description") or {}).values()]
            place_docs.append((p["id"], " ".join(names) + " " + " ".join(descs[:1])))
        self.place_bm25 = BM25Index(place_docs)
        self.place_char = CharNgramIndex(place_docs)

        intent_docs = [(intent, " ".join(exs)) for intent, exs in INTENT_EXEMPLARS.items()]
        self.intent_bm25 = BM25Index(intent_docs)
        self.intent_char = CharNgramIndex(intent_docs)

    def _fuse(self, bm25_hits: List[Tuple[str, float]], char_hits: List[Tuple[str, float]]) -> List[Tuple[str, float]]:
        max_b = bm25_hits[0][1] if bm25_hits else 1.0
        b_map = {k: v / max_b for k, v in bm25_hits}
        c_map = dict(char_hits)
        keys = set(b_map) | set(c_map)
        fused = [(k, 0.55 * c_map.get(k, 0.0) + 0.45 * b_map.get(k, 0.0)) for k in keys]
        fused.sort(key=lambda x: -x[1])
        return fused

    def search_places(self, query: str, top_k: int = 3, min_score: float = 0.28) -> List[Tuple[str, float]]:
        fused = self._fuse(self.place_bm25.query(query), self.place_char.query(query))
        return [(pid, sc) for pid, sc in fused[:top_k] if sc >= min_score]

    def classify_intent(self, query: str, min_char_sim: float = 0.14) -> Optional[str]:
        char_hits = self.intent_char.query(query)
        bm25_hits = self.intent_bm25.query(query)
        if not char_hits or char_hits[0][1] < min_char_sim:
            return None
        fused = self._fuse(bm25_hits, char_hits)
        return fused[0][0] if fused else None
