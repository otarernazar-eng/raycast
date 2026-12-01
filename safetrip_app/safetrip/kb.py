"""Local knowledge base (kb/places.jsonl): loading, names, fields, fuzzy place-name matching (kk/ru/en/translit)."""

from __future__ import annotations

import difflib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

def _resolve_data_dir() -> Path:
    """$SAFETRIP_DATA_DIR, then data/ next to the package, then ./data (cwd).

    First candidate containing kb/places.jsonl wins; otherwise the package-adjacent path is kept.
    """
    cands = []
    env = os.environ.get("SAFETRIP_DATA_DIR", "").strip()
    if env:
        cands.append(Path(env).expanduser())
    cands.append(Path(__file__).resolve().parent.parent / "data")
    cands.append(Path.cwd() / "data")
    for c in cands:
        if (c / "kb" / "places.jsonl").is_file():
            return c
    print("safetrip: WARNING: data directory not found (looked in: "
          + ", ".join(str(c) for c in cands) + "). Set SAFETRIP_DATA_DIR.", file=sys.stderr)
    return Path(__file__).resolve().parent.parent / "data"


DATA_DIR = _resolve_data_dir()

CYR = {
    "а": "a", "ә": "a", "б": "b", "в": "v", "г": "g", "ғ": "g", "д": "d",
    "е": "e", "ё": "e", "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k",
    "қ": "q", "л": "l", "м": "m", "н": "n", "ң": "ng", "о": "o", "ө": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ұ": "u", "ү": "u",
    "ф": "f", "х": "h", "һ": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "і": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def translit(text: str) -> str:
    return "".join(CYR.get(ch, ch) for ch in text.lower())


def skeleton(text: str) -> str:
    """Language-independent consonant skeleton: Bozzhyra / Bozjyra / Боджира / Бозжыраға -> 'bjr(g)'."""
    t = re.sub(r"[^a-z]", "", translit(text))
    for a, b in (("dzh", "j"), ("zh", "j"), ("dj", "j"), ("kh", "h"), ("sh", "s"),
                 ("ch", "c"), ("ts", "c"), ("q", "k"), ("w", "v"), ("x", "ks")):
        t = t.replace(a, b)
    t = re.sub(r"[zd]j", "j", t)
    t = re.sub(r"[aeiouy]", "", t)
    return re.sub(r"(.)\1+", r"\1", t)


def detect_lang(text: str) -> str:
    if re.search(r"[әғқңөұүһі]", text.lower()):
        return "kk"
    if re.search(r"[а-яё]", text.lower()):
        return "ru"
    return "en"


_SKIP_PREFIX = {"at", "in", "on", "to", "for", "of", "by", "the", "a", "an", "в", "на", "у", "к", "о", "по", "про", "из", "до", "с"}


class KnowledgeBase:
    def __init__(self, places: List[Dict[str, Any]]) -> None:
        self.places = places
        self.by_id = {p["id"]: p for p in places}
        self._alias_index: List[Tuple[str, str, str]] = []
        for p in places:
            names = [a for lst in p.get("names", {}).values() for a in lst] + list(p.get("aliases", []))
            for alias in set(names):
                sk = skeleton(alias)
                if sk:
                    self._alias_index.append((p["id"], sk, translit(re.sub(r"[^\w]", "", alias))))

    @classmethod
    def load(cls, path: Optional[str | Path] = None) -> "KnowledgeBase":
        path = Path(path) if path else DATA_DIR / "kb" / "places.jsonl"
        places = []
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                places.append(json.loads(line))
        return cls(places)

    def name(self, pid: str, lang: str) -> str:
        p = self.by_id.get(pid)
        if not p:
            return pid
        names = p.get("names", {})
        for lg in (lang, "ru", "en", "kk"):
            if names.get(lg):
                return names[lg][0]
        return pid

    def field(self, pid: str, fname: str, lang: str) -> Optional[Dict[str, Any]]:
        p = self.by_id.get(pid)
        if not p:
            return None
        versions = (p.get("fields") or {}).get(fname)
        if not versions:
            return None
        for lg in (lang, "ru", "en", "kk"):
            if versions.get(lg) and versions[lg].get("text"):
                return {"lang": lg, **versions[lg]}
        return None

    def coords(self, pid: str) -> Optional[Tuple[float, float]]:
        p = self.by_id.get(pid)
        if p and p.get("coordinates"):
            lon, lat = p["coordinates"]
            return float(lat), float(lon)
        return None

    def fuel_stations(self) -> List[str]:
        return self.service_places("fuel")

    def service_places(self, service: str) -> List[str]:
        return sorted(p["id"] for p in self.places if (p.get("services") or {}).get(service))

    @property
    def retriever(self):
        if not hasattr(self, "_retriever"):
            from safetrip.hybrid import HybridRetriever
            self._retriever = HybridRetriever(self.places)
        return self._retriever

    def is_sacred(self, pid: str) -> bool:
        p = self.by_id.get(pid)
        return bool(p and p.get("type") == "sacred")

    def find_places(self, text: str) -> List[str]:
        """Place IDs mentioned in the text, in order of appearance (handles case endings, translit, typos)."""
        tokens = re.findall(r"[\w]+", text.lower())
        found: List[Tuple[int, float, str]] = []
        for i in range(len(tokens)):
            if tokens[i] in _SKIP_PREFIX:
                continue
            for n in (1, 2, 3):
                if i + n > len(tokens):
                    continue
                window = "".join(tokens[i:i + n])
                sk = skeleton(window)
                tr = translit(window)
                if not sk:
                    continue
                for pid, alias_sk, alias_tr in self._alias_index:
                    diff = abs(len(sk) - len(alias_sk))
                    ratio = difflib.SequenceMatcher(None, sk, alias_sk).ratio()
                    exact = sk == alias_sk
                    # case endings (Бозжыраға, Бекет-Атаға) keep the alias skeleton as a prefix;
                    # typos need a very high similarity. This avoids matching glued neighbouring words.
                    prefix = len(alias_sk) >= 3 and diff <= 2 and (sk.startswith(alias_sk) or alias_sk.startswith(sk)) and len(sk) >= 3
                    typo = len(alias_sk) >= 4 and diff <= 1 and ratio >= 0.9
                    # short names with a case ending: "Ақтаудан", "Актауға" -> aktau (the skeleton "kt" is too short)
                    short_case = (len(alias_sk) < 3 and len(alias_tr) >= 5 and tr.startswith(alias_tr)
                                  and len(tr) - len(alias_tr) <= 4)
                    if not (exact or prefix or typo or short_case):
                        continue
                    # a fuzzy match glued from several words needs real words, not "мы стоим" ~ "Масат" or "бар ма"
                    if not exact and n > 1 and any(len(t) <= 3 for t in tokens[i:i + n]):
                        continue
                    if len(alias_sk) < 3 and not short_case and difflib.SequenceMatcher(None, tr, alias_tr).ratio() < 0.8:
                        continue
                    closeness = difflib.SequenceMatcher(None, tr, alias_tr).ratio()
                    found.append((i, (1.5 if exact else ratio) + 0.01 * n + 0.1 * closeness, pid))
        found.sort(key=lambda x: (x[0], -x[1]))
        # one word names one place: "бекет" has the same skeleton as "Бокты", keep the closest spelling only
        best_at: Dict[int, str] = {}
        for i, _, pid in found:
            best_at.setdefault(i, pid)
        out: List[str] = []
        for i, _, pid in found:
            if best_at[i] != pid or pid in out:
                continue
            out.append(pid)
        return out
