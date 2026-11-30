"""Multilingual (KK/RU/EN) text normalization, transliteration, hybrid retrieval, and intent detection."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from safetrip.sos import to_ascii_latin

# Canonical Mangystau alias normalization for typos, translit, and mixed-script queries
PLACE_SYNONYMS: Dict[str, List[str]] = {
    "BOZZHYRA": ["бозжыра", "бозжира", "боджира", "бозжіра", "bozzhyra", "bozjyra", "bozjira", "boszhira", "bozzyra"],
    "TUZBAIR": ["тузбаир", "тузбайыр", "тұзбайыр", "тұзбаир", "tuzbair", "tuzbayir", "tuzbayr", "tuzbair sor"],
    "BEKET_ATA": ["бекет ата", "бекет-ата", "бекетата", "beket ata", "beket-ata", "oglandy", "оғланды", "огланды"],
    "SHOPAN_ATA": ["шопан ата", "шопан-ата", "шопаната", "shopan ata", "shopan-ata"],
    "SHAKPAK_ATA": ["шакпак ата", "шақпақ ата", "шакпак-ата", "shakpak ata", "shakpak-ata"],
    "SULTAN_EPE": ["султан епе", "султан эпе", "сұлтан епе", "сұлтан үпі", "sultan epe", "sultan-epe"],
    "KARAMAN_ATA": ["караман ата", "қараман ата", "караман-ата", "karaman ata", "karaman-ata"],
    "MASAT_ATA": ["масат ата", "масат-ата", "masat ata", "masat-ata"],
    "SHERKALA": ["шеркала", "шерқала", "sherkala", "sherqala"],
    "AIRAKTY": ["айракты", "айрақты", "airakty", "ayrakty", "valley of castles", "долина замков"],
    "TORYSH": ["торыш", "долина шаров", "шары торыш", "torysh", "valley of balls"],
    "ZHYGYLGAN": ["жыгылган", "жығылған", "жигылган", "zhygylgan", "jigylgan"],
    "KAPAMSAY": ["капамсай", "қапамсай", "kapamsay", "kapamsai"],
    "KYZYLKUP": ["кызылкуп", "қызылкүп", "тирамису", "kyzylkup", "tiramisu"],
    "SAURA": ["саура", "saura", "черепашье озеро"],
    "TAMSHALY": ["тамшалы", "tamshaly"],
    "BLUE_BAY": ["голубая бухта", "көк шығанақ", "blue bay", "golubaya buhta"],
    "AKTAU": ["актау", "ақтау", "aktau", "aqtau"],
    "ZHANAOZEN": ["жанаозен", "жаңаөзен", "zhanaozen", "janaozen"],
    "SHETPE": ["шетпе", "shetpe"],
    "BEINEU": ["бейнеу", "beineu"],
    "FORT_SHEVCHENKO": ["форт-шевченко", "форт шевченко", "fort-shevchenko", "fort shevchenko"],
    "KURYK": ["курык", "құрық", "kuryk", "quryq"],
    "ZHETIBAY": ["жетыбай", "жетібай", "zhetibay", "jetibay"],
    "SENEK": ["сенек", "senek"],
    "KYZYLSAI": ["кызылсай", "қызылсай", "kyzylsai", "kyzylsay"],
    "USTYURT_RESERVE": ["устюрт", "үстірт", "устюртский заповедник", "ustyurt", "ustyurt reserve"],
    "KARAGIYE": ["карагие", "қарақия", "karagiye", "karakiya"],
    "DCHS_MANGYSTAU": ["дчс", "мчс", "112", "спасатели", "төтенше жағдай", "тжд", "emergency", "rescue", "dchs"],
}

KAZAKH_CHARS = set("әғқңөұүһіӘҒҚҢӨҰҮҺІ")
CYRILLIC_RE = re.compile(r"[а-яА-ЯёЁәғқңөұүһіӘҒҚҢӨҰҮҺІ]")


def detect_language(text: str, explicit_lang: Optional[str] = None) -> str:
    """Explicit lang always takes priority (Section 4.8)."""
    if explicit_lang:
        low = explicit_lang.strip().lower()
        if low in ("kk", "kz", "kaz"):
            return "kk"
        if low in ("ru", "rus"):
            return "ru"
        if low in ("en", "eng"):
            return "en"
    if any(ch in KAZAKH_CHARS for ch in text):
        return "kk"
    if CYRILLIC_RE.search(text):
        # Check common Kazakh words without diacritics
        low = text.lower()
        kk_markers = ("кайда", "канша", "бар ма", "бола ма", "жанармай", "жолмен", "керек", "улгерем")
        if any(m in low for m in kk_markers):
            return "kk"
        return "ru"
    return "en"


def normalize_text(text: str) -> str:
    low = text.lower().strip()
    low = low.replace("ё", "е").replace("-", " ")
    low = re.sub(r"[^\w\s]", " ", low, flags=re.UNICODE)
    low = re.sub(r"\s+", " ", low).strip()
    return low


def phonetic_key(text: str) -> str:
    """Transliterate and fold phonetic variants (zhy/ji/jy, q/k, u/y) for typo-tolerant matching."""
    lat = to_ascii_latin(normalize_text(text)).lower()
    lat = lat.replace("zh", "j").replace("dzh", "j").replace("dj", "j")
    lat = lat.replace("q", "k").replace("y", "i").replace("gh", "g")
    lat = re.sub(r"(.)\1+", r"\1", lat)
    return lat


def tokenize_multilingual(text: str) -> List[str]:
    norm = normalize_text(text)
    toks = norm.split()
    lat_toks = phonetic_key(text).split()
    # Include stem prefixes (len >= 5) to handle Kazakh/Russian inflections
    stems: List[str] = []
    for t in toks + lat_toks:
        if len(t) >= 6:
            stems.append(t[:5])
        if len(t) >= 8:
            stems.append(t[:7])
    return toks + lat_toks + stems


def detect_intents(question: str) -> Dict[str, Any]:
    """Classify computational vs KB intents and requested fields across KK/RU/EN."""
    q = normalize_text(question)
    q_lat = phonetic_key(question)
    combined = f"{q} {q_lat}"

    calc_intents: List[str] = []
    kb_fields: List[str] = []
    unanswerable_topics: List[str] = []

    # Computational intents
    if any(k in combined for k in (
        "закат", "темно", "стемнеет", "күн бат", "кун бат", "қараңғы", "sunset", "dark", "nightfall", "before dark"
    )):
        calc_intents.append("sunset_check")

    if any(k in combined for k in (
        "ближайш", "жақын", "жакын", "nearest", "closest"
    )) and any(k in combined for k in (
        "заправ", "азс", "жанармай", "бензин", "топлив", "fuel", "gas", "petrol", "station"
    )):
        calc_intents.append("nearest_fuel")
    elif any(k in combined for k in (
        "хватит ли топл", "хватит ли бенз", "запас хода", "жанармай жете", "бензин жете",
        "enough fuel", "enough gas", "fuel range", "make it on fuel", "остаток топлива"
    )):
        calc_intents.append("fuel_check")

    if any(k in combined for k in (
        "сколько ехать", "сколько км", "расстояни", "время в пути", "во сколько приед",
        "қанша уақыт", "қанша км", "қашықтық", "қашан жетем",
        "how far", "how long", "distance", "arrival time", "eta"
    )):
        calc_intents.append("route_info")

    if any(k in combined for k in (
        "безопасно ли", "можно ли ехать", "риск", "қауіпті ме", "қауіпсіз бе", "жалғыз бар",
        "is it safe", "safe to drive", "risk level", "drive alone"
    )):
        calc_intents.append("risk_check")

    # KB field intents
    if any(k in combined for k in (
        "правил", "вести себя", "дресс", "одежд", "можно ли фото", "нельзя", "этикет", "святын",
        "ереже", "зиярат", "киім", "тәртіп", "суретке", "қалай ұстау", "калай устау",
        "rule", "etiquette", "dress", "behavior", "behave", "allowed", "sacred", "mosque"
    )):
        kb_fields.append("rules")

    if any(k in combined for k in (
        "часы работы", "график", "когда открыт", "режим работы", "жұмыс уақыт", "ашық па",
        "opening hour", "open hour", "working hour", "schedule", "when open"
    )):
        kb_fields.append("hours")

    if any(k in combined for k in (
        "телефон", "контакт", "номер", "позвонить", "байланыс", "нөмір", "хабарлас",
        "phone", "contact", "number", "call", "hotline", "112"
    )):
        kb_fields.append("contacts")

    if any(k in combined for k in (
        "вода", "воды", "родник", "источник", "питьев", "су бар", "бұлақ", "ауыз су",
        "water", "spring", "drink"
    )):
        kb_fields.append("water")

    if any(k in combined for k in (
        "пропуск", "разрешени", "погран", "рұқсат", "рұқсатнама", "permit", "pass", "border"
    )):
        kb_fields.append("permit")

    if any(k in combined for k in (
        "дорог", "проехать", "добраться", "выезжать", "после дождя", "полный привод", "4wd", "2wd", "машин",
        "қай жолмен", "жол қандай", "жаңбырдан кейін", "шығуға бола ма",
        "road", "access", "get to", "drive to", "drive onto", "after rain", "surface", "sedan"
    )):
        kb_fields.append("access")

    # Detect explicit unanswerable/out-of-KB topics (for honest or partial abstention)
    if any(k in combined for k in (
        "wi fi", "wifi", "вайфай", "вай фай", "билет", "цена", "цены", "стоимость", "сколько стоит",
        "бағасы", "билет бағасы", "отел", "гостиниц", "қонақүй", "hotel", "ticket price", "entry fee",
        "аренда авто", "прокат авто", "автокөлік жалдау", "car rental", "курс валют", "exchange rate",
        "личный телефон гида", "номер гида", "private guide", "прогноз погоды завтра", "live weather",
        "расписание авиарейс", "ұшақ кестес", "flight schedule", "поезд", "train schedule"
    )):
        if any(k in combined for k in ("wi fi", "wifi", "вайфай", "вай фай")):
            unanswerable_topics.append("wifi")
        if any(k in combined for k in ("билет", "цена", "цены", "стоимость", "сколько стоит", "бағасы", "ticket", "price", "fee", "курс валют", "exchange rate")):
            unanswerable_topics.append("pricing")
        if any(k in combined for k in ("отел", "гостиниц", "қонақүй", "hotel")):
            unanswerable_topics.append("hotels")
        if any(k in combined for k in ("гида", "private guide")):
            unanswerable_topics.append("private_contacts")
        if any(k in combined for k in ("аренда", "прокат", "автокөлік жалдау", "rental")):
            unanswerable_topics.append("car_rental")
        if any(k in combined for k in ("авиарейс", "ұшақ", "flight", "поезд", "train")):
            unanswerable_topics.append("transport_schedule")
        if any(k in combined for k in ("погоды завтра", "live weather")):
            unanswerable_topics.append("live_weather")

    return {
        "calc_intents": calc_intents,
        "kb_fields": kb_fields,
        "unanswerable_topics": unanswerable_topics,
    }


class HybridPlaceRetriever:
    """Offline multilingual hybrid retriever: Synonym/Phonetic Entity Linker + BM25 + Char n-gram TF-IDF."""

    def __init__(self, places: Dict[str, Dict[str, Any]]):
        self.places = places
        self.place_ids: List[str] = list(places.keys())
        self.docs_tokens: List[List[str]] = []
        self.docs_text: List[str] = []
        self.alias_index: Dict[str, str] = {}

        for pid in self.place_ids:
            p = places[pid]
            parts: List[str] = [pid]
            for lang_key in ("name_ru", "name_kk", "name_en", "name"):
                if p.get(lang_key):
                    parts.append(str(p[lang_key]))
            for al in p.get("aliases") or []:
                parts.append(str(al))
            for field in (
                "description_ru", "description_kk", "description_en",
                "rules_ru", "rules_kk", "rules_en",
                "access_ru", "access_kk", "access_en",
                "type",
            ):
                if p.get(field):
                    parts.append(str(p[field]))

            doc_str = " ".join(parts)
            self.docs_text.append(f"{normalize_text(doc_str)} {phonetic_key(doc_str)}")
            self.docs_tokens.append(tokenize_multilingual(doc_str))

            # Build exact + phonetic alias index
            name_cands = [pid] + [str(p.get(k, "")) for k in ("name_ru", "name_kk", "name_en", "name")] + [
                str(a) for a in (p.get("aliases") or [])
            ]
            for syn in PLACE_SYNONYMS.get(pid, []):
                name_cands.append(syn)
            for cand in name_cands:
                cn = normalize_text(cand)
                if len(cn) >= 3:
                    self.alias_index[cn] = pid
                    pk = phonetic_key(cand)
                    if len(pk) >= 3:
                        self.alias_index[pk] = pid

        self.bm25 = BM25Okapi(self.docs_tokens) if self.docs_tokens else None
        self.char_vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=1)
        self.char_matrix = self.char_vec.fit_transform(self.docs_text) if self.docs_text else None

    def match_entity_direct(self, query: str) -> List[Tuple[str, float]]:
        """Direct synonym, stem, & phonetic substring match for place names."""
        qn = normalize_text(query)
        qp = phonetic_key(query)
        hits: Dict[str, float] = {}
        for alias, pid in self.alias_index.items():
            if len(alias) >= 4 and (alias in qn or alias in qp):
                score = 1.0 + min(0.5, len(alias) / 20.0)
                if score > hits.get(pid, 0.0):
                    hits[pid] = score
            elif len(alias) >= 6:
                stem = alias[:-1]
                if stem in qn or stem in qp:
                    score = 0.88 + min(0.35, len(stem) / 24.0)
                    if score > hits.get(pid, 0.0):
                        hits[pid] = score
        return sorted(hits.items(), key=lambda x: (-x[1], x[0]))

    def search(self, query: str, top_k: int = 5) -> List[Tuple[str, float]]:
        if not self.place_ids:
            return []

        n = len(self.place_ids)
        scores = np.zeros(n, dtype=float)

        # 1. BM25 score (normalized to [0, 1])
        q_toks = tokenize_multilingual(query)
        if self.bm25 is not None and q_toks:
            bm = np.array(self.bm25.get_scores(q_toks), dtype=float)
            if bm.max() > 0:
                scores += 0.40 * (bm / bm.max())

        # 2. Char n-gram TF-IDF cosine similarity (handles typos, Kazakh agglutination, translit)
        if self.char_matrix is not None:
            q_str = f"{normalize_text(query)} {phonetic_key(query)}"
            q_vec = self.char_vec.transform([q_str])
            cs = cosine_similarity(q_vec, self.char_matrix).ravel()
            scores += 0.45 * cs

        # 3. Direct entity/synonym boost
        direct = dict(self.match_entity_direct(query))
        for idx, pid in enumerate(self.place_ids):
            if pid in direct:
                scores[idx] += 0.65 * direct[pid]

        # 4. Type-aware boost (e.g., query asks about fuel station -> prefer type=="fuel" matching that town)
        qn = normalize_text(query)
        if any(k in qn for k in ("азс", "заправ", "жанармай", "fuel", "gas station", "petrol")):
            for idx, pid in enumerate(self.place_ids):
                if self.places[pid].get("type") == "fuel":
                    scores[idx] += 0.55

        ranked = sorted(
            [(self.place_ids[i], float(scores[i])) for i in range(n)],
            key=lambda x: (-x[1], x[0]),
        )
        return ranked[:top_k]

    def search_keyword_baseline(self, query: str, top_k: int = 3) -> List[Tuple[str, float]]:
        """Simple exact keyword overlap baseline for ablation comparison (Section 9 & 10)."""
        q_words = set(normalize_text(query).split())
        if not q_words:
            return []
        out: List[Tuple[str, float]] = []
        for idx, pid in enumerate(self.place_ids):
            doc_words = set(self.docs_text[idx].split())
            overlap = len(q_words & doc_words)
            if overlap > 0:
                out.append((pid, overlap / max(1, len(q_words))))
        out.sort(key=lambda x: (-x[1], x[0]))
        return out[:top_k]
