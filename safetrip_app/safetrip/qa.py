"""Offline assistant (Hybrid BM25 + Char N-gram TF-IDF retrieval, intent classification, templates).

Every substantive statement carries a citation: kb:place:<id>#<field> or calc:<trip_id>#<part>.
Distances/times/safety flags come from the route module, never from text generation.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from safetrip.assess import Mitigations
from safetrip.geo import Graph
from safetrip.kb import DATA_DIR, KnowledgeBase, detect_lang
from safetrip.slm import get_local_slm
from safetrip.sun import TZ_LOCAL, sunset

KEYWORDS: Dict[str, List[str]] = {
    "sunset": ["закат", "успе", "до темнот", "күн бат", "батқанға", "үлгер", "sunset", "before dark", "make it before"],
    "fuel": ["заправк", "азс", "бензин", "жанармай", "құю бекет", "жқс", "gas station", "petrol", "fuel", "refuel"],
    "water": ["где ближайшая вода", "где вода", "пресная вода", "родник", "колодец", "ауыз су", "бұлақ", "құдық",
              "nearest water", "drinking water", "spring", "well"],
    "medical": ["больниц", "медпункт", "скорая", "врач", "аурухана", "жедел жәрдем", "hospital", "clinic", "medical"],
    "route_info": ["маршрут до", "какой маршрут", "как доехать", "как добраться", "сколько км", "безопасно ли", "можно ли доехать",
                   "как проехать", "как попасть", "как поехать", "как ехать", "поехать на", "поехать в", "дорога до", "дорога на", "қай жолмен", "қалай бару", "қалай бар", "қалай жет", "неше км", "қауіпсіз бе",
                   "how to get", "how do we get", "how do i get", "how can i get", "route to", "directions to",
                   "which route", "how many km", "safe to drive", "drive to", "alone"],
    "hours": ["часы работы", "режим работы", "когда открыт", "во сколько открыт", "во скока открыв", "открываетс",
              "открываеться", "до скольки работ", "круглосуточно", "жұмыс уақыт", "қашан ашық", "түнде істей",
              "тәулік бойы", "opening hours", "working hours", "opening time", "what time does", "open at night", "24/7"],
    "phone": ["телефон", "контакт", "номер", "нөмір", "байланыс нөмір", "phone", "contact", "call"],
    "price": ["цена", "стоимость", "сколько стоит", "билет", "баға", "қанша тұрады", "price", "ticket", "cost", "fee"],
    "rules": ["правил", "что нельзя", "как вести себя", "как одеться", "ереже", "қағида", "тәртіп", "қалай киін",
              "rule", "etiquette", "allowed", "behave", "dress code"],
    "description": ["расскаж", "что такое", "что за место", "описани", "туралы", "айтып бер", "не бұл", "деген не",
                    "tell me about", "what is", "describe"],
}
SIGNAL_WORDS = ("phone signal", "cell signal", "mobile signal", "signal at", "signal in", "coverage", "mobile network",
                "есть ли связь", "связь есть", "ловит ли", "сотовая связь", "мобильная связь",
                "байланыс бар", "байланыс жоқ", "ұялы байланыс", "связь", "связи", "svyaz", "сеть", "интернет",
                "internet", "желі")
# "after rain": the place description says what rain does to the ground there
RAIN_WORDS = ("дожд", "ливн", "жаңбыр", "жауын", "rain")
# "one car / no 4WD / solo": answered with the place, its access roads from the graph and the safety measures
SOLO_WORDS = ("одной машин", "одна машин", "одну машин", "в одиночку", "одному ", "без 4wd", "без 4х4", "без 4x4",
              "без полного привода", "кроссовер", "бір машин", "бір көлік", "жалғыз", "4wd-сыз",
              "solo", "one car", "single car", "single vehicle", "without 4x4", "without 4wd", "without a 4x4",
              "without another 4x4")
NEAREST_WORDS = ("ближайш", "где ", "ең жақын", "қайда", "nearest", "closest", "where")
INTENT_ORDER = ["sunset", "fuel", "water", "medical", "route_info", "hours", "phone", "price", "rules", "description"]
KB_FIELD_INTENTS = ("rules", "hours", "phone", "price", "description")

OUT_OF_SCOPE = ["отел", "гостиниц", "қонақүй", "hotel", "hostel", "wifi", "wi-fi", "вайфай", "прогноз погоды", "weather forecast"]

FIELD_LABEL = {
    "rules": {"ru": "правила посещения", "kk": "бару ережелері", "en": "visiting rules"},
    "hours": {"ru": "часы работы", "kk": "жұмыс уақыты", "en": "opening hours"},
    "phone": {"ru": "официальный телефон", "kk": "ресми телефон", "en": "official phone number"},
    "price": {"ru": "цена билета", "kk": "билет бағасы", "en": "ticket price"},
    "description": {"ru": "описание", "kk": "сипаттама", "en": "description"},
}

T = {
    "rules": {
        "ru": "Правила посещения — {place}: {text}",
        "kk": "{place} — бару ережелері: {text}",
        "en": "Visiting rules for {place}: {text}",
    },
    "hours": {"ru": "Часы работы — {place}: {text}", "kk": "{place} — жұмыс уақыты: {text}", "en": "Opening hours for {place}: {text}"},
    "phone": {"ru": "Телефон — {place}: {text}", "kk": "{place} — телефон: {text}", "en": "Phone for {place}: {text}"},
    "price": {"ru": "Стоимость — {place}: {text}", "kk": "{place} — бағасы: {text}", "en": "Price for {place}: {text}"},
    "description": {"ru": "{place}: {text}", "kk": "{place}: {text}", "en": "{place}: {text}"},
    "partial_missing": {
        "ru": "Нет данных по полю: {missing}.",
        "kk": "Мына өріс бойынша дерек жоқ: {missing}.",
        "en": "No data available for: {missing}.",
    },
    "sunset_yes": {
        "ru": "Да. Расчётное прибытие в {arrival}, закат в {sunset}. Запас времени — {margin}.",
        "kk": "Иә. Есептік жету уақыты — {arrival}, күн {sunset}-де батады. Уақыт қоры — {margin}.",
        "en": "Yes. Estimated arrival is {arrival}, sunset is at {sunset}. Time margin: {margin}.",
    },
    "sunset_no": {
        "ru": "Нет. Расчётное прибытие в {arrival}, закат в {sunset}. Опоздание — {margin}.",
        "kk": "Жоқ. Есептік жету уақыты — {arrival}, күн {sunset}-де батады. Кешігу — {margin}.",
        "en": "No. Estimated arrival is {arrival}, sunset is at {sunset}. You would be {margin} late.",
    },
    "fuel": {
        "ru": "Ближайшая заправка — {name}: {km} км по графу, около {minutes} мин в пути.",
        "kk": "Ең жақын жанармай құю бекеті — {name}: граф бойынша {km} км, жолда шамамен {minutes} мин.",
        "en": "The nearest fuel station is {name}: {km} km along the road graph, about {minutes} min.",
    },
    "water": {
        "ru": "Ближайший источник воды — {name}: {km} км по графу, около {minutes} мин в пути.",
        "kk": "Ең жақын су көзі — {name}: граф бойынша {km} км, жолда шамамен {minutes} мин.",
        "en": "The nearest water source is {name}: {km} km along the road graph, about {minutes} min.",
    },
    "medical": {
        "ru": "Ближайший медпункт — {name}: {km} км по графу, около {minutes} мин в пути.",
        "kk": "Ең жақын медициналық пункт — {name}: граф бойынша {km} км, жолда шамамен {minutes} мин.",
        "en": "The nearest medical post is {name}: {km} km along the road graph, about {minutes} min.",
    },
    "route_ok": {
        "ru": "Маршрут {src} → {dst}: {km} км, около {minutes} мин ({legs}). {warn}",
        "kk": "{src} → {dst} бағыты: {km} км, шамамен {minutes} мин ({legs}). {warn}",
        "en": "Route {src} → {dst}: {km} km, about {minutes} min ({legs}). {warn}",
    },
    "access": {"ru": "Подъезд по графу дорог: {flags}.", "kk": "Жол графы бойынша кіре беріс: {flags}.",
               "en": "Access roads in the road graph: {flags}."},
    "flag_4wd": {"ru": "бездорожье, нужен 4WD", "kk": "жолсыз учаске, 4WD қажет", "en": "off-road, 4WD needed"},
    "flag_nocov": {"ru": "участки без сотовой связи", "kk": "ұялы байланыссыз аймақ", "en": "stretches without mobile coverage"},
    "warn_4wd_nocov": {
        "ru": "Есть бездорожье (нужен 4WD) и участок без сотовой связи; не рекомендуется ехать одной машиной.",
        "kk": "Жолсыз учаске (4WD қажет) және байланыссыз аймақ бар; жалғыз көлікпен бару ұсынылмайды.",
        "en": "Includes off-road/4WD sections and no mobile coverage; driving alone is not recommended.",
    },
    "warn_road_ok": {
        "ru": "Специальных ограничений по приводу на графе нет.",
        "kk": "Граф бойынша жетекке арнайы шектеу жоқ.",
        "en": "No 4WD-only restrictions on this graph route.",
    },
    "abstain": {
        "ru": "В базе нет нужных данных: {missing}. Уточните вопрос или добавьте эти сведения в пакет.",
        "kk": "Базада қажетті деректер жоқ: {missing}. Сұрақты нақтылаңыз немесе деректерді пакетке қосыңыз.",
        "en": "The local database has no data for this: {missing}. Please refine the question or add the data to the package.",
    },
}

MISSING_TEXT = {
    "context": {"ru": "текущий узел, цель и время в контексте вопроса",
                "kk": "сұрақ контекстіндегі ағымдағы түйін, мақсат және уақыт",
                "en": "current node, target and time in the question context"},
    "place": {"ru": "название места в вопросе", "kk": "сұрақтағы орын атауы", "en": "a place name in the question"},
    "route": {"ru": "маршрут между точками в графе", "kk": "графтағы нүктелер арасындағы бағыт",
              "en": "a route between the points in the graph"},
    "sunset": {"ru": "время заката для цели", "kk": "мақсат үшін күн бату уақыты", "en": "sunset time for the target"},
    "fuel": {"ru": "доступные заправки", "kk": "қолжетімді жанармай бекеттері", "en": "available fuel stations"},
    "water": {"ru": "источники воды", "kk": "су көздері", "en": "water sources"},
    "medical": {"ru": "медпункты", "kk": "медициналық пункттер", "en": "medical posts"},
    "intent": {"ru": "понятный тип вопроса (правила, закат, заправка, маршрут, описание)",
               "kk": "түсінікті сұрақ түрі (ереже, күн батуы, жанармай, бағыт, сипаттама)",
               "en": "a recognizable question type (rules, sunset, fuel, route, description)"},
}


def _classify_all(text: str) -> List[str]:
    low = text.lower()
    if any(oos in low for oos in OUT_OF_SCOPE):
        return []
    hits = [intent for intent in INTENT_ORDER if any(k in low for k in KEYWORDS[intent])]
    # "phone signal", "есть ли связь", "байланыс бар ма" ask about mobile coverage, not a phone number:
    # the place description says whether there is coverage.
    if any(k in low for k in SIGNAL_WORDS):
        hits = [h for h in hits if h != "phone"] or ["description"]
    if not hits and any(k in low for k in RAIN_WORDS):
        hits = ["description"]
    # "во сколько открывается АЗС", "ЖҚС жұмыс уақыты": opening hours of that station, not the nearest one
    if "hours" in hits and not any(k in low for k in NEAREST_WORDS):
        hits = [h for h in hits if h not in ("fuel", "water", "medical")]
    # Do not let generic "what is" add "description" when a specific field/action intent already matched
    if "description" in hits and len(hits) > 1:
        explicit_desc = any(k in low for k in ("расскаж", "описани", "туралы", "айтып бер", "tell me about", "describe"))
        if not explicit_desc:
            hits = [h for h in hits if h != "description"]
    return hits


def _abstain(qid: str, lang: str, missing: str) -> Dict[str, Any]:
    return {"qid": qid, "lang": lang, "answer": T["abstain"][lang].format(missing=missing),
            "citations": [], "abstained": True}


def _hm(dt: datetime) -> str:
    return dt.astimezone(TZ_LOCAL).strftime("%H:%M")


def _margin(delta: timedelta, lang: str) -> str:
    mins = int(abs(delta).total_seconds() // 60)
    h, m = divmod(mins, 60)
    unit = {"ru": ("ч", "мин"), "kk": ("сағ", "мин"), "en": ("h", "min")}[lang]
    return f"{h} {unit[0]} {m} {unit[1]}" if h else f"{m} {unit[1]}"


MITIGATION_RULES = (
    ("sor_wet", ("солончак", "сор", "гряз", "застря", "увяз", "батпақ", "сорда", "salt flat", "stuck", "mud")),
    ("heat_water", ("вода", "воды", "жара", "жары", "су ", "ыстық", "drinking water", "heat", "dehydrat")),
    ("wind_dust", ("ветер", "ветр", "пыл", "жел", "шаң", "wind", "dust")),
    ("cliff_camp", ("обрыв", "край", "жарқабақ", "cliff", "edge")),
    ("single_vehicle_offroad", ("одной машин", "одному", "один без", "жалғыз көлік", "single vehicle", "one car")),
    ("permit_required", ("пропуск", "заповедник", "рұқсатнама", "permit", "restricted")),
)


class Assistant:
    """Hybrid RAG + deterministic graph/calc assistant + optional on-device SLM (100% offline)."""

    def __init__(
        self,
        graph: Graph,
        kb: KnowledgeBase,
        trips: Optional[Dict[str, Dict[str, Any]]] = None,
        use_slm: bool = False,
    ) -> None:
        self.graph, self.kb, self.trips = graph, kb, trips or {}
        self.use_slm = use_slm
        self.mitigations = Mitigations.load()

    def _safety_mitigation(self, qid: str, lang: str, low_text: str) -> Optional[Dict[str, Any]]:
        for factor_code, kws in MITIGATION_RULES:
            if any(k in low_text for k in kws):
                row = next((r for r in self.mitigations.rows if r["factor"] == factor_code), None)
                if row:
                    text = row.get(f"text_{lang}") or row.get("text_ru", "")
                    return {
                        "qid": qid,
                        "lang": lang,
                        "answer": text,
                        "citations": [f"kb:mitigation:{row['code']}"],
                        "abstained": False,
                    }
        return None

    @staticmethod
    def load_trips(*paths: Path) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        for p in paths:
            if p and Path(p).exists():
                for line in Path(p).read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        t = json.loads(line)
                        out[str(t.get("trip_id"))] = t
        return out

    def ask(self, q: Dict[str, Any], use_slm: Optional[bool] = None) -> Dict[str, Any]:
        active_slm = self.use_slm if use_slm is None else use_slm
        qid = str(q.get("qid", "?"))
        text = str(q.get("question", ""))
        lang = q.get("lang") or detect_lang(text)  # explicit lang has priority over detection
        if lang not in ("ru", "kk", "en"):
            lang = detect_lang(text)
        res = self._ask_core(q, qid, text, lang, allow_mitigation=active_slm)
        if active_slm:
            if not res.get("abstained"):
                res["slm"] = get_local_slm().grounded_commentary(text, res["answer"], lang)
            else:
                res["slm"] = {"used": False, "model": get_local_slm().MODEL_ID, "mode": "guardrail_abstain", "tip": ""}
        return res

    def _ask_core(self, q: Dict[str, Any], qid: str, text: str, lang: str, allow_mitigation: bool = False) -> Dict[str, Any]:
        ctx = q.get("context") or {}

        intents = _classify_all(text)
        low = text.lower()
        explicit_places = self.kb.find_places(text)
        if allow_mitigation and not intents and not explicit_places and not any(oos in low for oos in OUT_OF_SCOPE):
            mit_hit = self._safety_mitigation(qid, lang, low)
            if mit_hit:
                return mit_hit

        # "можно ли на Бозжыру одной машиной?": the one-car answer below, not a guessed intent
        solo_q = bool(explicit_places) and any(k in low for k in SOLO_WORDS)
        if not intents and not solo_q and not any(oos in low for oos in OUT_OF_SCOPE):
            hyb_intent = self.kb.retriever.classify_intent(text)
            if hyb_intent:
                intents = [hyb_intent]

        mentioned = explicit_places
        if not mentioned and intents:
            hyb_places = self.kb.retriever.search_places(text, top_k=2, min_score=0.35)
            mentioned = [pid for pid, _ in hyb_places]

        intent = intents[0] if intents else None
        if mentioned and intent in (None, "route_info", "description") and any(k in low for k in SOLO_WORDS):
            routed = self._route_info(qid, lang, ctx, mentioned, text) if intent == "route_info" else None
            if routed is not None and "calc" in routed:
                return routed  # a built route already carries the 4WD / one-car warning
            return self._solo_safety(qid, lang, mentioned[0], low)
        if intent == "sunset":
            return self._sunset(qid, lang, ctx, mentioned)
        if intent in ("fuel", "water", "medical"):
            services = [i for i in intents if i in ("fuel", "water", "medical")]
            res = self._nearest_service(qid, lang, ctx, mentioned, intent)
            # "nearest hospital and gas station": answer every service asked about
            for extra in services[1:]:
                more = self._nearest_service(qid, lang, ctx, mentioned, extra)
                if res.get("abstained") or more.get("abstained"):
                    continue
                res["answer"] += " " + more["answer"]
                res["citations"] += [c for c in more["citations"] if c not in res["citations"]]
                res.setdefault("calc", {}).update(more.get("calc", {}))
            return res
        if intent == "route_info":
            return self._route_info(qid, lang, ctx, mentioned, text)

        place = mentioned[0] if mentioned else None
        if place is None and intent in KB_FIELD_INTENTS:
            for key in ("target", "node"):
                if ctx.get(key) in self.kb.by_id:
                    place = ctx[key]
                    break

        kb_intents = [i for i in intents if i in KB_FIELD_INTENTS]
        if kb_intents:
            if kb_intents == ["phone"] and place is None:
                return _abstain(qid, lang, FIELD_LABEL["phone"][lang])
            if place is None:
                return _abstain(qid, lang, MISSING_TEXT["place"][lang])
            # "часы работы АЗС в Шетпе и у Бозжыры", "связь на Бозжыре и Бекет-Ата": answer for each named place
            # Only with a joining word, otherwise an ordinary word that resembles a name ("керек" ~ Құрық) would add a place.
            joined = bool(re.search(r"(^|\s)(и|или|мен|және|немесе|and|or)(\s|$)|/", low))
            targets = explicit_places[:3] if joined and len(explicit_places) > 1 and place == explicit_places[0] else [place]
            found_parts: List[str] = []
            cites: List[str] = []
            missing_parts: List[str] = []
            for tgt in targets:
                pname = self.kb.name(tgt, lang)
                for fld_name in kb_intents:
                    fld = self.kb.field(tgt, fld_name, lang)
                    if fld:
                        found_parts.append(T[fld_name][lang].format(place=pname, text=fld["text"]))
                        cites.append(f"kb:place:{tgt}#{fld_name}")
                    else:
                        missing_parts.append(f"{FIELD_LABEL[fld_name][lang]} — {pname}")
            if not found_parts:
                return _abstain(qid, lang, "; ".join(missing_parts))
            answer = " ".join(found_parts)
            if missing_parts:
                answer += " " + T["partial_missing"][lang].format(missing="; ".join(missing_parts))
            return {"qid": qid, "lang": lang, "answer": answer, "citations": cites, "abstained": False}

        # Bare place name ("Бозжыра?") means "describe it"; longer unknown questions abstain honestly
        if intent is None and place is not None and len(text.split()) <= 3:
            fld = self.kb.field(place, "description", lang)
            if fld:
                return {
                    "qid": qid, "lang": lang,
                    "answer": T["description"][lang].format(place=self.kb.name(place, lang), text=fld["text"]),
                    "citations": [f"kb:place:{place}#description"], "abstained": False,
                }
        if allow_mitigation and intent is None and not any(oos in low for oos in OUT_OF_SCOPE):
            mit_hit = self._safety_mitigation(qid, lang, low)
            if mit_hit:
                return mit_hit
        return _abstain(qid, lang, MISSING_TEXT["intent"][lang])

    def _solo_safety(self, qid: str, lang: str, place: str, low: str) -> Dict[str, Any]:
        parts: List[str] = []
        cites: List[str] = []
        fld = self.kb.field(place, "description", lang)
        if fld:
            parts.append(T["description"][lang].format(place=self.kb.name(place, lang), text=fld["text"]))
            cites.append(f"kb:place:{place}#description")
        edges = [e for e in self.graph.edges if place in (e.get("from"), e.get("to"))]
        needs_4wd = any(e.get("requires_4wd") or e.get("offroad") for e in edges)
        no_cov = any(e.get("no_coverage") for e in edges)
        flags = [T["flag_4wd"][lang]] if needs_4wd else []
        flags += [T["flag_nocov"][lang]] if no_cov else []
        calc_key = f"calc:{qid}#access"
        calc: Dict[str, Any] = {}
        if flags:
            parts.append(T["access"][lang].format(flags=", ".join(flags)))
            cites.append(calc_key)
            calc[calc_key] = {"place": place, "edges": [e["id"] for e in edges],
                              "requires_4wd": needs_4wd, "no_coverage": no_cov}
        codes = ["second_vehicle"]
        if needs_4wd and any(k in low for k in ("4wd", "4x4", "4х4", "кроссовер", "полного привода", "crossover")):
            codes.append("use_4wd_vehicle")
        for code in codes:
            row = next((r for r in self.mitigations.rows if r.get("code") == code), None)
            if row:
                parts.append(row.get(f"text_{lang}") or row.get("text_ru", ""))
                cites.append(f"kb:mitigation:{code}")
        res: Dict[str, Any] = {"qid": qid, "lang": lang, "answer": " ".join(parts), "citations": cites, "abstained": False}
        if calc:
            res["calc"] = calc
        return res

    # ---- calculators ----
    def _sunset(self, qid: str, lang: str, ctx: Dict[str, Any], mentioned: List[str]) -> Dict[str, Any]:
        node = ctx.get("node")
        target = ctx.get("target") or (mentioned[0] if mentioned else None)
        now_s = ctx.get("now")
        if not node or not target or not now_s:
            return _abstain(qid, lang, MISSING_TEXT["context"][lang])
        path = self.graph.shortest_path(node, target)
        if path is None:
            return _abstain(qid, lang, MISSING_TEXT["route"][lang])
        now = datetime.fromisoformat(now_s)
        if now.tzinfo is None:
            now = now.replace(tzinfo=TZ_LOCAL)
        minutes = sum(e["minutes"] for e in path)
        arrival = now + timedelta(minutes=minutes)
        trip = self.trips.get(str(ctx.get("trip_id")), {})
        sunset_dt: Optional[datetime] = None
        if ctx.get("sunset_at"):
            sunset_dt = datetime.fromisoformat(ctx["sunset_at"])
        else:
            for d in trip.get("days", []):
                for w in d.get("night_windows") or []:
                    if w.get("node") in (None, target):
                        sunset_dt = datetime.fromisoformat(w["sunset_at"])
        if sunset_dt is None:
            c = self.graph.coords.get(target) or self.kb.coords(target)
            if c is None:
                return _abstain(qid, lang, MISSING_TEXT["sunset"][lang])
            sunset_dt = sunset(arrival.astimezone(TZ_LOCAL).date(), c[0], c[1])
        if sunset_dt is None:
            return _abstain(qid, lang, MISSING_TEXT["sunset"][lang])
        if sunset_dt.tzinfo is None:
            sunset_dt = sunset_dt.replace(tzinfo=TZ_LOCAL)
        ok = arrival <= sunset_dt
        key = "sunset_yes" if ok else "sunset_no"
        answer = T[key][lang].format(
            arrival=_hm(arrival), sunset=_hm(sunset_dt), margin=_margin(sunset_dt - arrival, lang)
        )
        ref = str(ctx.get("trip_id") or qid)
        return {
            "qid": qid, "lang": lang, "answer": answer, "citations": [f"calc:{ref}#route"], "abstained": False,
            "calc": {f"calc:{ref}#route": {
                "from": node, "to": target, "distance_km": round(sum(e["km"] for e in path), 1),
                "drive_min": round(minutes), "now": now.isoformat(timespec="minutes"),
                "arrival": arrival.isoformat(timespec="minutes"), "sunset": sunset_dt.isoformat(timespec="minutes"),
                "edges": [e["id"] for e in path]}},
        }

    def _nearest_service(
        self, qid: str, lang: str, ctx: Dict[str, Any], mentioned: List[str], service: str
    ) -> Dict[str, Any]:
        trip = self.trips.get(str(ctx.get("trip_id")), {})
        if service == "fuel":
            candidates = ctx.get("fuel_available") or trip.get("fuel_available") or self.kb.fuel_stations()
        else:
            candidates = self.kb.service_places(service)
        # "nearest hospital from Tuzbair": the generic word "больница" may also match a hospital's
        # own name; the starting point is the mentioned place that is NOT itself such a service.
        origin = [p for p in mentioned if p not in set(candidates or [])] or mentioned
        node = ctx.get("node") or (origin[0] if origin else None)
        if not node:
            return _abstain(qid, lang, MISSING_TEXT["context"][lang])
        if not candidates:
            return _abstain(qid, lang, MISSING_TEXT[service][lang])
        reach = self.graph.search(node)
        cands = [(reach[s][0], s) for s in candidates if s in reach]
        if not cands:
            return _abstain(qid, lang, MISSING_TEXT["route"][lang])
        cands.sort(key=lambda x: (x[0], x[1]))
        km, sid = cands[0]
        minutes = round(sum(e["minutes"] for e in reach[sid][2]))
        name = self.kb.name(sid, lang)
        ref = str(ctx.get("trip_id") or qid)
        calc_key = f"calc:{ref}#nearest_{service}"
        return {
            "qid": qid, "lang": lang,
            "answer": T[service][lang].format(name=name, km=round(km + 1e-9, 1), minutes=minutes),
            "citations": [f"kb:place:{sid}#name", calc_key], "abstained": False,
            "calc": {calc_key: {
                "from": node, "station": sid, "distance_km": round(km + 1e-9, 1), "drive_min": minutes,
                "edges": [e["id"] for e in reach[sid][2]], "candidates": [{"id": s, "km": round(d, 1)} for d, s in cands]}},
        }

    def _route_info(self, qid: str, lang: str, ctx: Dict[str, Any], mentioned: List[str], text: str = "") -> Dict[str, Any]:
        # Without a context node, a start point is read from the text only when the question names one
        # ("из X в Y", "from X to Y", "X-тен Y-ға"). Otherwise extra fuzzy matches ("бекет" ~ "Бокты")
        # would turn "how do we get to Beket-Ata?" into a made-up route between two places.
        has_from = bool(re.search(r"(^|\s)(из|от|from|бастап)\s|\w+(дан|ден|тан|тен|нан|нен)(\s|$)", text.lower())) if text else True
        src = ctx.get("node") or (mentioned[0] if len(mentioned) >= 2 and has_from else None)
        dst = ctx.get("target") or ((mentioned[1] if has_from and len(mentioned) >= 2 else mentioned[0]) if mentioned else None)
        if not src or not dst or src == dst:
            if dst:
                fld = self.kb.field(dst, "description", lang)
                if fld:
                    ans = T["description"][lang].format(place=self.kb.name(dst, lang), text=fld["text"])
                    ans += " " + T["partial_missing"][lang].format(missing=MISSING_TEXT["context"][lang])
                    return {"qid": qid, "lang": lang, "answer": ans,
                            "citations": [f"kb:place:{dst}#description"], "abstained": False}
            return _abstain(qid, lang, MISSING_TEXT["context"][lang])

        path = self.graph.shortest_path(src, dst)
        if path is None:
            return _abstain(qid, lang, MISSING_TEXT["route"][lang])
        km = round(sum(e["km"] for e in path) + 1e-9, 1)
        minutes = round(sum(e["minutes"] for e in path))
        nodes_seq = [src] + [e["to"] for e in path]
        legs_str = " → ".join(self.kb.name(n, lang) for n in nodes_seq)
        has_hazard = any(e.get("requires_4wd") or e.get("no_coverage") or e.get("offroad") for e in path)
        warn = T["warn_4wd_nocov" if has_hazard else "warn_road_ok"][lang]
        ref = str(ctx.get("trip_id") or qid)
        return {
            "qid": qid, "lang": lang,
            "answer": T["route_ok"][lang].format(
                src=self.kb.name(src, lang), dst=self.kb.name(dst, lang),
                km=km, minutes=minutes, legs=legs_str, warn=warn,
            ),
            "citations": [f"calc:{ref}#route"], "abstained": False,
            "calc": {f"calc:{ref}#route": {
                "from": src, "to": dst, "distance_km": km, "drive_min": minutes,
                "edges": [e["id"] for e in path], "nodes": nodes_seq}},
        }


class BaselineAssistant(Assistant):
    """Simple exact-substring baseline without skeleton normalization, hybrid BM25/TF-IDF, or partial answers."""

    def _exact_places(self, text: str) -> List[str]:
        low = text.lower()
        hits = []
        for p in self.kb.places:
            names = [n.lower() for lst in p.get("names", {}).values() for n in lst]
            for nm in names:
                if len(nm) >= 3 and re.search(rf"(?<!\w){re.escape(nm)}(?!\w)", low):
                    hits.append(p["id"])
                    break
        return hits

    def ask(self, q: Dict[str, Any]) -> Dict[str, Any]:
        qid = str(q.get("qid", "?"))
        text = str(q.get("question", ""))
        lang = q.get("lang") or detect_lang(text)
        if lang not in ("ru", "kk", "en"):
            lang = detect_lang(text)
        ctx = q.get("context") or {}
        low = text.lower()
        if any(oos in low for oos in OUT_OF_SCOPE):
            return _abstain(qid, lang, MISSING_TEXT["intent"][lang])
        intent = next((it for it in ("sunset", "fuel", "hours", "phone", "price", "rules", "description")
                       if any(k in low for k in KEYWORDS[it])), None)
        mentioned = self._exact_places(text)
        if intent == "sunset":
            return self._sunset(qid, lang, ctx, mentioned)
        if intent == "fuel":
            return self._nearest_service(qid, lang, ctx, mentioned, "fuel")
        place = mentioned[0] if mentioned else None
        if intent in KB_FIELD_INTENTS and place:
            fld = self.kb.field(place, intent, lang)
            if fld:
                return {"qid": qid, "lang": lang,
                        "answer": T[intent][lang].format(place=self.kb.name(place, lang), text=fld["text"]),
                        "citations": [f"kb:place:{place}#{intent}"], "abstained": False}
            return _abstain(qid, lang, f"{FIELD_LABEL[intent][lang]} — {self.kb.name(place, lang)}")
        return _abstain(qid, lang, MISSING_TEXT["intent"][lang])


def resolve_source(ref: str, kb: KnowledgeBase, lang: str = "ru", calc: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Open a citation: returns the exact kb field or calc record it points to."""
    if ref.startswith("kb:place:"):
        body = ref[len("kb:place:"):]
        pid, _, fname = body.partition("#")
        p = kb.by_id.get(pid)
        if not p:
            return None
        if fname == "name":
            return {"ref": ref, "kind": "kb", "title": kb.name(pid, lang), "field": "name",
                    "text": ", ".join(p.get("names", {}).get(lang) or p["names"].get("ru", [])),
                    "source": p.get("source"), "source_date": p.get("source_date"), "verified": p.get("verified", False)}
        fld = kb.field(pid, fname, lang)
        if not fld:
            return None
        return {"ref": ref, "kind": "kb", "title": kb.name(pid, lang), "field": fname, "text": fld["text"],
                "translated": fld.get("translated", False), "source": p.get("source"),
                "source_date": p.get("source_date"), "verified": p.get("verified", False)}
    if ref.startswith("kb:mitigation:"):
        code = ref[len("kb:mitigation:"):]
        row = next((r for r in Mitigations.load().rows if r["code"] == code), None)
        if not row:
            return None
        return {
            "ref": ref,
            "kind": "kb",
            "title": code,
            "field": "mitigation",
            "text": row.get(f"text_{lang}") or row.get("text_ru", ""),
            "source": "SafeTrip Mitigations / ДЧС Мангистау",
            "source_date": "2026-11-30",
            "verified": True,
            "translated": False,
        }
    if ref.startswith("calc:") and calc and ref in calc:
        return {"ref": ref, "kind": "calc", "data": calc[ref]}
    return None
