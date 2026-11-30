"""Offline trilingual (KK/RU/EN) assistant with deterministic route calc, KB citations, and calibrated abstention."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from safetrip.geo import RoadGraph, TZ_AKTAU, compute_night_window
from safetrip.nlp import HybridPlaceRetriever, detect_intents, detect_language

MISSING_TOPIC_LABELS: Dict[str, Dict[str, str]] = {
    "wifi": {
        "ru": "сведения о наличии Wi-Fi",
        "kk": "Wi-Fi туралы мәліметтер",
        "en": "Wi-Fi availability information",
    },
    "pricing": {
        "ru": "актуальные цены и стоимость билетов",
        "kk": "билеттер мен қызметтердің өзекті бағасы",
        "en": "current ticket prices and fees",
    },
    "hotels": {
        "ru": "информация об отелях и бронировании",
        "kk": "қонақүйлер мен брондау туралы ақпарат",
        "en": "hotel and booking information",
    },
    "private_contacts": {
        "ru": "личные контакты гидов (в базе только официальные телефоны организаций)",
        "kk": "гидтердің жеке байланыс нөмірлері (базада тек ресми телефондар бар)",
        "en": "personal guide contacts (only official organization contacts are stored)",
    },
    "car_rental": {
        "ru": "условия и контакты проката автомобилей",
        "kk": "автокөлік жалдау шарттары мен байланыстары",
        "en": "car rental availability and contacts",
    },
    "transport_schedule": {
        "ru": "расписание авиарейсов и поездов",
        "kk": "ұшақтар мен пойыздардың кестесі",
        "en": "flight and train schedules",
    },
    "live_weather": {
        "ru": "актуальный онлайн-прогноз погоды",
        "kk": "ауа райының онлайн болжамы",
        "en": "live online weather forecast",
    },
    "hours": {
        "ru": "часы работы объекта",
        "kk": "нысанның жұмыс уақыты",
        "en": "opening hours",
    },
    "contacts": {
        "ru": "официальные контактные телефоны для этого объекта",
        "kk": "бұл нысанның ресми байланыс телефондары",
        "en": "official contact phone numbers for this place",
    },
    "rules": {
        "ru": "правила посещения",
        "kk": "бару ережелері",
        "en": "visiting rules",
    },
    "water": {
        "ru": "данные об источниках питьевой воды",
        "kk": "ауыз су көздері туралы деректер",
        "en": "drinking water source data",
    },
    "permit": {
        "ru": "данные о пропускном режиме",
        "kk": "рұқсатнама тәртібі туралы деректер",
        "en": "permit requirements",
    },
    "access": {
        "ru": "данные о состоянии подъездной дороги",
        "kk": "кірме жолдың жағдайы туралы деректер",
        "en": "road access details",
    },
}


def _abstain_msg(lang: str, missing_desc: str) -> str:
    if lang == "kk":
        return f"Жергілікті дерекқорда бұл сұраққа жауап беру үшін деректер жеткіліксіз: {missing_desc} жоқ."
    if lang == "en":
        return f"Insufficient data in the offline knowledge base to answer this: missing {missing_desc}."
    return f"В локальной базе недостаточно данных для ответа: отсутствуют {missing_desc}."


def _partial_note(lang: str, missing_desc: str) -> str:
    if lang == "kk":
        return f"Алайда базада мына деректер жоқ: {missing_desc}."
    if lang == "en":
        return f"However, the offline base does not contain: {missing_desc}."
    return f"Однако в локальной базе отсутствуют: {missing_desc}."


def _place_name(place: Dict[str, Any], lang: str) -> str:
    return (
        place.get(f"name_{lang}")
        or place.get("name_ru")
        or place.get("name_en")
        or place.get("name")
        or place.get("id", "")
    )


def _place_field(place: Dict[str, Any], field: str, lang: str) -> Optional[str]:
    val = place.get(f"{field}_{lang}")
    if val:
        return str(val)
    val_plain = place.get(field)
    if val_plain:
        if isinstance(val_plain, dict):
            return str(val_plain.get(lang) or val_plain.get("ru") or val_plain.get("en") or "")
        if isinstance(val_plain, list):
            return "; ".join(str(x) for x in val_plain)
        return str(val_plain)
    return None


def _parse_dt(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ_AKTAU)
    return dt


class OfflineAssistant:
    """Offline trilingual assistant combining deterministic geo-calc + hybrid KB retrieval."""

    def __init__(
        self,
        graph: RoadGraph,
        places: Dict[str, Dict[str, Any]],
        trips_by_id: Optional[Dict[str, Dict[str, Any]]] = None,
        retrieval_threshold: float = 0.42,
        use_keyword_baseline: bool = False,
    ):
        self.graph = graph
        self.places = places
        self.trips_by_id = trips_by_id or {}
        self.retriever = HybridPlaceRetriever(places)
        self.retrieval_threshold = retrieval_threshold
        self.use_keyword_baseline = use_keyword_baseline

    def _find_place(self, question: str) -> Tuple[Optional[str], float]:
        if self.use_keyword_baseline:
            hits = self.retriever.search_keyword_baseline(question, top_k=1)
            if not hits or hits[0][1] < 0.25:
                return None, 0.0
            return hits[0]
        hits = self.retriever.search(question, top_k=1)
        if not hits or hits[0][1] < self.retrieval_threshold:
            return None, 0.0
        return hits[0]

    def _handle_sunset(self, lang: str, ctx: Dict[str, Any]) -> Dict[str, Any]:
        trip_id = str(ctx.get("trip_id") or "CALC")
        node = ctx.get("node")
        target = ctx.get("target")
        now_raw = ctx.get("now")

        missing = [k for k, v in (("node", node), ("target", target), ("now", now_raw)) if not v]
        if missing:
            desc = ", ".join(missing)
            return {"answer": _abstain_msg(lang, desc), "citations": [], "abstained": True}

        sp = self.graph.shortest_path(str(node), str(target))
        if sp is None:
            return {
                "answer": _abstain_msg(lang, f"маршрут {node} → {target}" if lang == "ru" else f"route {node} -> {target}"),
                "citations": [],
                "abstained": True,
            }

        dist_km, edges = sp
        drive_min = sum(e.drive_min for e in edges)
        now_dt = _parse_dt(str(now_raw))
        arrival_dt = now_dt + timedelta(minutes=drive_min)

        # Resolve sunset & next_sunrise from context, trip, or NOAA solar formula
        sunset_dt: Optional[datetime] = None
        next_sunrise_dt: Optional[datetime] = None
        if ctx.get("sunset_at"):
            sunset_dt = _parse_dt(str(ctx["sunset_at"]))
            if ctx.get("next_sunrise_at"):
                next_sunrise_dt = _parse_dt(str(ctx["next_sunrise_at"]))
            else:
                next_sunrise_dt = sunset_dt + timedelta(hours=15)
        elif trip_id in self.trips_by_id:
            t_rec = self.trips_by_id[trip_id]
            for nw in list(t_rec.get("night_windows") or []) + [
                nw for d in (t_rec.get("days") or []) for nw in (d.get("night_windows") or [])
            ]:
                if str(nw.get("node")) == str(target):
                    sunset_dt = _parse_dt(nw["sunset_at"])
                    next_sunrise_dt = _parse_dt(nw["next_sunrise_at"])
                    break

        if sunset_dt is None or next_sunrise_dt is None:
            lon, lat = self.graph.node_coords.get(str(target), (51.17, 43.65))
            if str(target) in self.places and self.places[str(target)].get("coordinates"):
                lon, lat = self.places[str(target)]["coordinates"][:2]
            sunset_dt, next_sunrise_dt = compute_night_window(now_dt.date(), lon=lon, lat=lat, tz=TZ_AKTAU)

        arr_str = arrival_dt.strftime("%H:%M")
        sun_str = sunset_dt.strftime("%H:%M")
        is_after = sunset_dt < arrival_dt < next_sunrise_dt
        margin_min = int(round((sunset_dt - arrival_dt).total_seconds() / 60.0))

        if not is_after and margin_min >= 0:
            if lang == "kk":
                ans = f"Иә, сағат {arr_str}-де жетесіз ({round(dist_km, 1)} км, {int(round(drive_min))} мин). Күн {sun_str}-де батады, уақыт қоры — {margin_min} мин."
            elif lang == "en":
                ans = f"Yes. Estimated arrival is at {arr_str} ({round(dist_km, 1)} km, {int(round(drive_min))} min), {margin_min} min before sunset ({sun_str})."
            else:
                ans = f"Да. Расчётное прибытие в {arr_str} ({round(dist_km, 1)} км, {int(round(drive_min))} мин), закат в {sun_str}. Запас времени — {margin_min} мин."
        else:
            late_min = max(1, int(round((arrival_dt - sunset_dt).total_seconds() / 60.0)))
            if lang == "kk":
                ans = f"Жоқ, күн батқаннан кейін жетесіз: есептік келу уақыты {arr_str}, күн {sun_str}-де батады (+{late_min} мин кешігу). Ертерек шығыңыз."
            elif lang == "en":
                ans = f"No. Estimated arrival is {arr_str}, which is {late_min} min after sunset ({sun_str}). Depart earlier."
            else:
                ans = f"Нет. Расчётное прибытие в {arr_str} — на {late_min} мин позже заката ({sun_str}). Выезжайте раньше."

        return {"answer": ans, "citations": [f"calc:{trip_id}#route"], "abstained": False}

    def _handle_nearest_fuel(self, lang: str, ctx: Dict[str, Any]) -> Dict[str, Any]:
        trip_id = str(ctx.get("trip_id") or "CALC")
        node = ctx.get("node")
        if not node:
            desc = "текущий узел (node)" if lang == "ru" else ("ағымдағы нүкте (node)" if lang == "kk" else "current location node")
            return {"answer": _abstain_msg(lang, desc), "citations": [], "abstained": True}

        # Determine candidate available fuel stations
        stations = ctx.get("available_fuel_stations") or ctx.get("fuel_stations")
        if stations is None and trip_id in self.trips_by_id:
            stations = self.trips_by_id[trip_id].get("available_fuel_stations")
        if stations is None:
            stations = [pid for pid, p in self.places.items() if p.get("type") == "fuel"]

        station_set = {str(s) for s in stations}
        if not station_set:
            desc = "доступные заправки на маршруте" if lang == "ru" else ("қолжетімді жанармай бекеттері" if lang == "kk" else "available fuel stations")
            return {"answer": _abstain_msg(lang, desc), "citations": [], "abstained": True}

        dists = self.graph.shortest_distances_from(str(node))
        candidates: List[Tuple[float, str, float]] = []
        for sid in station_set:
            if sid in dists:
                d_km, edges = dists[sid]
                d_min = sum(e.drive_min for e in edges)
                candidates.append((round(d_km, 9), sid, d_min))

        if not candidates:
            desc = "достижимые заправки по графу дорог" if lang == "ru" else ("жол графы бойынша қолжетімді АЗС" if lang == "kk" else "reachable fuel stations on the road graph")
            return {"answer": _abstain_msg(lang, desc), "citations": [], "abstained": True}

        # Tie-break by smaller station ID (Section 4.8)
        candidates.sort(key=lambda x: (x[0], x[1]))
        best_km, best_id, best_min = candidates[0]
        place = self.places.get(best_id) or {"id": best_id, "name_ru": best_id, "name_kk": best_id, "name_en": best_id}
        pname = _place_name(place, lang)

        cits = [f"calc:{trip_id}#nearest_fuel"]
        if best_id in self.places:
            cits.insert(0, f"kb:place:{best_id}#name")

        if lang == "kk":
            ans = f"Ең жақын қолжетімді жанармай құю бекеті — {pname} ({best_id}): жол графы бойынша {round(best_km, 1)} км (~{int(round(best_min))} мин)."
        elif lang == "en":
            ans = f"The nearest available fuel station is {pname} ({best_id}): {round(best_km, 1)} km by road (~{int(round(best_min))} min)."
        else:
            ans = f"Ближайшая доступная заправка — {pname} ({best_id}): {round(best_km, 1)} км по графу дорог (~{int(round(best_min))} мин)."

        return {"answer": ans, "citations": cits, "abstained": False}

    def _handle_fuel_check(self, lang: str, ctx: Dict[str, Any]) -> Dict[str, Any]:
        trip_id = str(ctx.get("trip_id") or "CALC")
        node = ctx.get("node")
        target = ctx.get("target")
        avail_range = ctx.get("available_range_km")
        if avail_range is None and ctx.get("full_range_km") is not None and ctx.get("fuel_fraction") is not None:
            avail_range = float(ctx["full_range_km"]) * float(ctx["fuel_fraction"])
        if avail_range is None and trip_id in self.trips_by_id:
            veh = self.trips_by_id[trip_id].get("vehicle") or {}
            if veh.get("full_range_km") is not None and veh.get("fuel_fraction") is not None:
                avail_range = float(veh["full_range_km"]) * float(veh["fuel_fraction"])

        missing = [k for k, v in (("node", node), ("target", target), ("available_range_km", avail_range)) if v is None]
        if missing:
            return {"answer": _abstain_msg(lang, ", ".join(missing)), "citations": [], "abstained": True}

        sp = self.graph.shortest_path(str(node), str(target))
        if sp is None:
            return {"answer": _abstain_msg(lang, f"route {node}->{target}"), "citations": [], "abstained": True}

        dist_km, _ = sp
        avail_range = float(avail_range)
        threshold = 0.80 * avail_range
        if dist_km > threshold:
            if lang == "kk":
                ans = f"Жоқ, тәуекел бар: {round(dist_km, 1)} км қашықтық {round(avail_range, 1)} км жүріс қорының 80% шегінен ({round(threshold, 1)} км) асып кетеді. Жанармай құйыңыз."
            elif lang == "en":
                ans = f"No, risky: {round(dist_km, 1)} km exceeds the 80% safe threshold ({round(threshold, 1)} km) of your {round(avail_range, 1)} km range. Refuel first."
            else:
                ans = f"Нет, есть риск fuel_gap: {round(dist_km, 1)} км превышает безопасный порог 80% ({round(threshold, 1)} км) от доступного запаса хода {round(avail_range, 1)} км. Заправьтесь заранее."
        else:
            if lang == "kk":
                ans = f"Иә, жетеді: {round(dist_km, 1)} км қашықтық {round(avail_range, 1)} км қордың 80% шегінде ({round(threshold, 1)} км)."
            elif lang == "en":
                ans = f"Yes: {round(dist_km, 1)} km is within the 80% safe threshold ({round(threshold, 1)} km) of your {round(avail_range, 1)} km range."
            else:
                ans = f"Да, запаса хватает: {round(dist_km, 1)} км укладывается в безопасный порог 80% ({round(threshold, 1)} км) от доступного хода {round(avail_range, 1)} км."

        return {"answer": ans, "citations": [f"calc:{trip_id}#fuel"], "abstained": False}

    def _handle_route_info(self, lang: str, ctx: Dict[str, Any]) -> Dict[str, Any]:
        trip_id = str(ctx.get("trip_id") or "CALC")
        node = ctx.get("node")
        target = ctx.get("target")
        if not node or not target:
            return {"answer": _abstain_msg(lang, "node, target"), "citations": [], "abstained": True}
        sp = self.graph.shortest_path(str(node), str(target))
        if sp is None:
            return {"answer": _abstain_msg(lang, f"route {node}->{target}"), "citations": [], "abstained": True}
        dist_km, edges = sp
        drive_min = sum(e.drive_min for e in edges)
        eta_str = ""
        if ctx.get("now"):
            arr = _parse_dt(str(ctx["now"])) + timedelta(minutes=drive_min)
            eta_str = arr.strftime("%H:%M")

        if lang == "kk":
            ans = f"{node} → {target} маршруты: {round(dist_km, 1)} км, шамамен {int(round(drive_min))} мин."
            if eta_str:
                ans += f" Есептік келу уақыты: {eta_str}."
        elif lang == "en":
            ans = f"Route {node} → {target}: {round(dist_km, 1)} km, approx. {int(round(drive_min))} min."
            if eta_str:
                ans += f" Estimated arrival: {eta_str}."
        else:
            ans = f"Маршрут {node} → {target}: {round(dist_km, 1)} км, расчётное время в пути {int(round(drive_min))} мин."
            if eta_str:
                ans += f" Прибытие около {eta_str}."
        return {"answer": ans, "citations": [f"calc:{trip_id}#route"], "abstained": False}

    def answer(self, question_rec: Dict[str, Any]) -> Dict[str, Any]:
        qid = str(question_rec.get("qid") or "Q-000")
        question = str(question_rec.get("question") or "").strip()
        lang = detect_language(question, question_rec.get("lang"))
        ctx = question_rec.get("context") or {}

        intents = detect_intents(question)
        calc_intents: List[str] = intents["calc_intents"]
        kb_fields: List[str] = intents["kb_fields"]
        unans_topics: List[str] = intents["unanswerable_topics"]

        # 1. Computational intents when trip/node context is present
        if "sunset_check" in calc_intents and ctx:
            res = self._handle_sunset(lang, ctx)
            return {"qid": qid, **res}
        if "nearest_fuel" in calc_intents and ctx:
            res = self._handle_nearest_fuel(lang, ctx)
            return {"qid": qid, **res}
        if "fuel_check" in calc_intents and ctx:
            res = self._handle_fuel_check(lang, ctx)
            return {"qid": qid, **res}
        if "route_info" in calc_intents and ctx.get("node") and ctx.get("target"):
            res = self._handle_route_info(lang, ctx)
            return {"qid": qid, **res}

        # If computational question was asked WITHOUT required context (and no KB place field)
        if calc_intents and not kb_fields and not ctx:
            if "sunset_check" in calc_intents:
                desc = "текущая точка, цель и время выезда" if lang == "ru" else ("ағымдағы нүкте, мақсат және шығу уақыты" if lang == "kk" else "current node, destination, and departure time")
                return {"qid": qid, "answer": _abstain_msg(lang, desc), "citations": [], "abstained": True}
            if "nearest_fuel" in calc_intents:
                desc = "текущее местоположение (узел графа)" if lang == "ru" else ("ағымдағы орналасқан жер (граф түйіні)" if lang == "kk" else "current location node")
                return {"qid": qid, "answer": _abstain_msg(lang, desc), "citations": [], "abstained": True}

        # 2. Purely unanswerable topic with no answerable KB intent
        if unans_topics and not kb_fields and not calc_intents:
            missing_str = ", ".join(MISSING_TOPIC_LABELS[t][lang] for t in unans_topics if t in MISSING_TOPIC_LABELS)
            return {
                "qid": qid,
                "answer": _abstain_msg(lang, missing_str or "запрошенные сведения"),
                "citations": [],
                "abstained": True,
            }

        # 3. Knowledge Base retrieval
        place_id: Optional[str] = None
        if ctx.get("place_id") and str(ctx["place_id"]) in self.places:
            place_id = str(ctx["place_id"])
        elif ctx.get("target") and str(ctx["target"]) in self.places and (kb_fields or "risk_check" in calc_intents):
            place_id = str(ctx["target"])
        else:
            place_id, _ = self._find_place(question)

        if not place_id or place_id not in self.places:
            desc = (
                "запись об этом объекте в локальной базе знаний"
                if lang == "ru"
                else ("бұл нысан туралы жергілікті білім базасындағы жазба" if lang == "kk" else "a matching place record in the offline knowledge base")
            )
            return {"qid": qid, "answer": _abstain_msg(lang, desc), "citations": [], "abstained": True}

        place = self.places[place_id]
        pname = _place_name(place, lang)

        # Determine requested fields to extract
        requested_fields = list(kb_fields)
        if not requested_fields:
            if "risk_check" in calc_intents:
                requested_fields = ["access", "description"]
            else:
                requested_fields = ["description"]

        answered_parts: List[str] = []
        citations: List[str] = []
        missing_parts: List[str] = []

        for field in requested_fields:
            val = _place_field(place, field, lang)
            if val:
                answered_parts.append(val)
                citations.append(f"kb:place:{place_id}#{field}")
            else:
                if field in MISSING_TOPIC_LABELS:
                    missing_parts.append(MISSING_TOPIC_LABELS[field][lang])

        for ut in unans_topics:
            if ut in MISSING_TOPIC_LABELS:
                missing_parts.append(MISSING_TOPIC_LABELS[ut][lang])

        if not answered_parts:
            miss_str = ", ".join(missing_parts) if missing_parts else (
                "запрошенные сведения для данного объекта"
                if lang == "ru"
                else ("осы нысан бойынша сұралған мәліметтер" if lang == "kk" else "the requested details for this place")
            )
            return {"qid": qid, "answer": _abstain_msg(lang, miss_str), "citations": [], "abstained": True}

        # Compose respectful, grounded response
        body = " ".join(answered_parts)
        if lang == "kk":
            ans = f"{pname}: {body}"
        elif lang == "en":
            ans = f"{pname}: {body}"
        else:
            ans = f"{pname}: {body}"

        if missing_parts:
            ans = f"{ans} {_partial_note(lang, ', '.join(missing_parts))}"

        return {
            "qid": qid,
            "answer": ans,
            "citations": citations,
            "abstained": False,
        }
