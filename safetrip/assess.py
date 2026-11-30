"""Deterministic route calculation, 12-factor risk assessment, mitigations, and trilingual summaries."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Set, Tuple

from safetrip import DATA_AS_OF
from safetrip.geo import Edge, RoadGraph, TZ_AKTAU, compute_night_window

FACTOR_TO_DEFAULT_MITIGATION: Dict[str, str] = {
    "fuel_gap": "fuel_at_start",
    "no_coverage_long": "offline_comms_checkin",
    "sor_wet": "avoid_wet_sor",
    "after_sunset": "depart_earlier",
    "heat_water": "carry_more_water",
    "single_vehicle_offroad": "add_second_vehicle",
    "vehicle_mismatch": "use_4wd_vehicle",
    "long_drive": "split_driving_day",
    "wind_dust": "wait_out_wind",
    "cliff_camp": "move_camp_from_cliff",
    "permit_required": "check_permit_before_departure",
    "sacred_site_rules": "follow_sacred_site_rules",
}


def _clean_num(val: float, digits: int = 1) -> float | int:
    r = round(val, digits)
    if abs(r - round(r)) < 1e-9:
        return int(round(r))
    return r


def _parse_dt(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ_AKTAU)
    return dt


def _get_weather(
    trip: Dict[str, Any],
    day_obj: Dict[str, Any],
    edge_id: Optional[str] = None,
) -> Dict[str, Optional[float]]:
    base = trip.get("weather") or {}
    if not isinstance(base, dict):
        base = {}
    day_w = day_obj.get("weather") or {}
    if not isinstance(day_w, dict):
        day_w = {}

    day_num_str = str(day_obj.get("day", 1))
    by_day = (base.get("by_day") or {}).get(day_num_str, {}) if isinstance(base.get("by_day"), dict) else {}

    edge_w: Dict[str, Any] = {}
    if edge_id:
        for container in (
            (base.get("by_edge") or {}),
            (trip.get("weather_by_edge") or {}),
            (day_w.get("by_edge") or {}),
            (day_obj.get("edge_weather") or {}),
        ):
            if isinstance(container, dict) and edge_id in container and isinstance(container[edge_id], dict):
                edge_w.update(container[edge_id])

    merged: Dict[str, Optional[float]] = {}
    for key in ("temp_c", "gust_m_s", "rain_72h_mm"):
        val = None
        for src in (edge_w, day_w, by_day, base):
            if key in src and src[key] is not None:
                val = float(src[key])
                break
        merged[key] = val
    return merged


def _validate_trip_input(trip: Dict[str, Any]) -> List[str]:
    missing: List[str] = []
    if not trip.get("days") or not isinstance(trip.get("days"), list):
        missing.append("days")
    else:
        for idx, d in enumerate(trip["days"]):
            if not isinstance(d, dict):
                missing.append(f"days[{idx}]")
                continue
            if not d.get("nodes") or len(d["nodes"]) < 2:
                missing.append(f"days[{idx}].nodes")
            if not d.get("start_at"):
                missing.append(f"days[{idx}].start_at")

    vehicle = trip.get("vehicle")
    if not isinstance(vehicle, dict):
        missing.append("vehicle")
    else:
        for k in ("drive", "full_range_km", "fuel_fraction"):
            if vehicle.get(k) is None:
                missing.append(f"vehicle.{k}")

    for k in ("vehicles", "people", "water_l"):
        if trip.get(k) is None:
            missing.append(k)

    # Weather must have temp_c, gust_m_s, rain_72h_mm either at trip level or in every day
    if trip.get("days") and isinstance(trip["days"], list):
        for idx, d in enumerate(trip["days"]):
            if not isinstance(d, dict):
                continue
            w = _get_weather(trip, d, None)
            for wk in ("temp_c", "gust_m_s", "rain_72h_mm"):
                if w.get(wk) is None:
                    field_name = f"weather.{wk}"
                    if field_name not in missing:
                        missing.append(field_name)
    elif not isinstance(trip.get("weather"), dict):
        missing.append("weather")

    return missing


def _build_trilingual_summary(
    risk: str,
    factors: List[Dict[str, Any]],
    mitigations: List[Dict[str, Any]],
    mit_catalog: Dict[str, Dict[str, Any]],
    total_km: float,
    total_min: float,
    missing_fields: Optional[List[str]] = None,
) -> Tuple[str, str, str]:
    if risk == "insufficient_data":
        mf = ", ".join(missing_fields or ["данные маршрута"])
        return (
            f"Недостаточно данных для оценки риска. Укажите недостающие поля: {mf}.",
            f"Тәуекелді бағалау үшін деректер жеткіліксіз. Жетіспейтін өрістер: {mf}.",
            f"Insufficient data to assess route risk. Missing required fields: {mf}.",
        )

    if not factors:
        return (
            f"Маршрут длиной {_clean_num(total_km)} км (~{round(total_min)} мин) оценён как зелёный: факторов риска не выявлено.",
            f"Ұзындығы {_clean_num(total_km)} км (~{round(total_min)} мин) маршрут жасыл деңгейде: тәуекел факторлары анықталмады.",
            f"The {_clean_num(total_km)} km route (~{round(total_min)} min) is assessed as green: no risk factors detected.",
        )

    ru_parts: List[str] = []
    kk_parts: List[str] = []
    en_parts: List[str] = []

    for f in factors:
        code = f["code"]
        ev = f.get("evidence") or {}
        seg = f.get("segment", "")
        if code == "fuel_gap":
            d_km = ev.get("distance_km")
            av_km = ev.get("available_range_km")
            ru_parts.append(f"На участке {seg} ({d_km} км без заправки) превышен порог 80% от доступного запаса хода {av_km} км.")
            kk_parts.append(f"{seg} учаскесінде (жанармайсыз {d_km} км) {av_km} км қолжетімді жүріс қорының 80% шегінен асып кетті.")
            en_parts.append(f"Segment {seg} ({d_km} km without fuel) exceeds 80% of the available {av_km} km range.")
        elif code == "sor_wet":
            rain = ev.get("rain_72h_mm")
            ru_parts.append(f"Участок солончака {seg} опасен после осадков ({rain} мм за 72 ч).")
            kk_parts.append(f"{seg} солончак учаскесі жауын-шашыннан кейін қауіпті (72 сағатта {rain} мм).")
            en_parts.append(f"Salt flat (sor) segment {seg} is hazardous after {rain} mm of rain in 72h.")
        elif code == "vehicle_mismatch":
            ru_parts.append(f"Участок {seg} требует полного привода (4WD), текущий привод: {ev.get('drive')}.")
            kk_parts.append(f"{seg} учаскесі толық жетекті (4WD) талап етеді, қазіргі көлік: {ev.get('drive')}.")
            en_parts.append(f"Segment {seg} requires 4WD, but the vehicle is {ev.get('drive')}.")
        elif code == "no_coverage_long":
            ru_parts.append(f"Длинный участок без связи {seg}: {ev.get('distance_km')} км ({ev.get('drive_min')} мин).")
            kk_parts.append(f"Байланыссыз ұзақ учаске {seg}: {ev.get('distance_km')} км ({ev.get('drive_min')} мин).")
            en_parts.append(f"Long no-coverage stretch {seg}: {ev.get('distance_km')} km ({ev.get('drive_min')} min).")
        elif code == "single_vehicle_offroad":
            ru_parts.append(f"Выезд одной машиной на бездорожье без связи ({seg}).")
            kk_parts.append(f"Байланыссыз жолсыз жерге жалғыз көлікпен шығу ({seg}).")
            en_parts.append(f"Single vehicle on off-road without cellular coverage ({seg}).")
        elif code == "after_sunset":
            ru_parts.append(f"Прибытие в точку {seg} в тёмное время суток ({ev.get('arrival_at')}).")
            kk_parts.append(f"{seg} нүктесіне қараңғы уақытта жету ({ev.get('arrival_at')}).")
            en_parts.append(f"Arrival at {seg} after sunset ({ev.get('arrival_at')}).")
        elif code == "heat_water":
            ru_parts.append(f"Жара {ev.get('temp_c')} °C при запасе воды {ev.get('water_l_per_person_day')} л/чел/сут (< 5 л).")
            kk_parts.append(f"{ev.get('temp_c')} °C ыстықта су қоры {ev.get('water_l_per_person_day')} л/адам/тәулік (< 5 л).")
            en_parts.append(f"Heat {ev.get('temp_c')} °C with only {ev.get('water_l_per_person_day')} L/person/day water (< 5 L).")
        elif code == "long_drive":
            ru_parts.append(f"Слишком долгое вождение за день {f.get('day')}: {ev.get('drive_min')} мин (> 480 мин).")
            kk_parts.append(f"{f.get('day')}-күні көлік жүргізу уақыты тым ұзақ: {ev.get('drive_min')} мин (> 480 мин).")
            en_parts.append(f"Excessive driving time on day {f.get('day')}: {ev.get('drive_min')} min (> 480 min).")
        elif code == "wind_dust":
            ru_parts.append(f"Сильные порывы ветра на открытом участке {seg}: {ev.get('gust_m_s')} м/с.")
            kk_parts.append(f"{seg} ашық учаскесінде қатты жел екпіні: {ev.get('gust_m_s')} м/с.")
            en_parts.append(f"Strong wind gusts on open segment {seg}: {ev.get('gust_m_s')} m/s.")
        elif code == "cliff_camp":
            ru_parts.append(f"Стоянка {seg} слишком близко к обрыву: {ev.get('distance_to_cliff_m')} м (< 30 м).")
            kk_parts.append(f"{seg} тұрағы жарқабаққа тым жақын: {ev.get('distance_to_cliff_m')} м (< 30 м).")
            en_parts.append(f"Camp/stop {seg} is too close to cliff edge: {ev.get('distance_to_cliff_m')} m (< 30 m).")
        elif code == "permit_required":
            ru_parts.append(f"Участок {seg} находится в зоне, требующей пропуск.")
            kk_parts.append(f"{seg} учаскесі рұқсатнама талап ететін аймақта орналасқан.")
            en_parts.append(f"Segment {seg} enters a permit-required zone.")
        elif code == "sacred_site_rules":
            ru_parts.append(f"Маршрут включает сакральное место ({seg}) — соблюдайте правила посещения.")
            kk_parts.append(f"Маршрут киелі орынды ({seg}) қамтиды — зиярат ету ережелерін сақтаңыз.")
            en_parts.append(f"Route includes sacred site ({seg}) — observe visitor etiquette.")

    # Append top mitigation actions
    for m in mitigations[:3]:
        row = mit_catalog.get(m["code"])
        if row:
            if row.get("text_ru"):
                ru_parts.append(row["text_ru"])
            if row.get("text_kk"):
                kk_parts.append(row["text_kk"])
            if row.get("text_en"):
                en_parts.append(row["text_en"])

    return " ".join(ru_parts), " ".join(kk_parts), " ".join(en_parts)


def assess_trip(
    trip: Dict[str, Any],
    graph: RoadGraph,
    places: Optional[Dict[str, Dict[str, Any]]] = None,
    mit_by_factor: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    mit_by_code: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Assess a single trip according to Sections 4.1–4.7 & 5.1."""
    trip_id = str(trip.get("trip_id") or "T-UNKNOWN")
    places = places or {}
    mit_by_factor = mit_by_factor or {}
    mit_by_code = mit_by_code or {}

    missing = _validate_trip_input(trip)
    if missing:
        s_ru, s_kk, s_en = _build_trilingual_summary("insufficient_data", [], [], mit_by_code, 0, 0, missing)
        return {
            "trip_id": trip_id,
            "risk": "insufficient_data",
            "missing_fields": missing,
            "segments": [],
            "factors": [],
            "mitigations": [],
            "summary_ru": s_ru,
            "summary_kk": s_kk,
            "summary_en": s_en,
            "data_as_of": DATA_AS_OF,
        }

    days: List[Dict[str, Any]] = trip["days"]
    num_days = max(1, len(days))
    vehicle = trip["vehicle"]
    drive_type = str(vehicle["drive"]).strip().upper()
    is_4wd = drive_type in ("4WD", "AWD", "4X4")
    full_range_km = float(vehicle["full_range_km"])
    fuel_fraction = float(vehicle["fuel_fraction"])
    vehicles_count = int(trip["vehicles"])
    people_count = int(trip["people"])
    water_l = float(trip["water_l"])
    water_per_person_day = water_l / (max(1, people_count) * num_days)

    available_fuel_stations: Set[str] = set(
        str(x) for x in (trip.get("available_fuel_stations") or trip.get("fuel_stations") or [])
    )
    sacred_nodes_input: Set[str] = set(
        str(x) for x in (trip.get("sacred_sites") or trip.get("sacred_nodes") or [])
    )
    permit_zones_input: Set[str] = set(
        str(x) for x in (trip.get("permit_zones") or trip.get("restricted_zones") or trip.get("permit_nodes") or [])
    )
    node_types: Dict[str, str] = {
        str(k): str(v).lower() for k, v in (trip.get("node_types") or trip.get("point_types") or {}).items()
    }

    # Global night windows map by node
    trip_night_windows: Dict[str, List[Dict[str, str]]] = {}
    for nw in trip.get("night_windows") or []:
        if isinstance(nw, dict) and nw.get("node"):
            trip_night_windows.setdefault(str(nw["node"]), []).append(nw)

    segments_out: List[Dict[str, Any]] = []
    factors_raw: List[Dict[str, Any]] = []
    seen_factors: Set[Tuple[str, str, int]] = set()

    def add_factor(code: str, segment: str, day_num: int, evidence: Dict[str, Any]) -> None:
        key = (code, segment, day_num)
        if key not in seen_factors:
            seen_factors.add(key)
            factors_raw.append({
                "code": code,
                "segment": segment,
                "day": day_num,
                "evidence": evidence,
            })

    # Flatten traversed edges across days with metadata for fuel & coverage intervals
    # Each item: (day_num, edge)
    traversed_edges: List[Tuple[int, Edge]] = []
    day_summaries: List[Dict[str, Any]] = []
    total_km_exact = 0.0
    total_drive_min_exact = 0.0
    route_nodes_all: List[str] = []

    for d_idx, day_obj in enumerate(days):
        day_num = int(day_obj.get("day", d_idx + 1))
        nodes = [str(n) for n in day_obj["nodes"]]
        start_dt = _parse_dt(str(day_obj["start_at"]))
        current_dt = start_dt

        # Index stops by node for this day
        stops_list = day_obj.get("stops") or []
        stops_by_node: Dict[str, List[Dict[str, Any]]] = {}
        for st in stops_list:
            if isinstance(st, dict) and st.get("node"):
                stops_by_node.setdefault(str(st["node"]), []).append(st)

        # Night windows for this day
        day_nw: Dict[str, List[Dict[str, str]]] = {}
        for nw in day_obj.get("night_windows") or []:
            if isinstance(nw, dict) and nw.get("node"):
                day_nw.setdefault(str(nw["node"]), []).append(nw)

        day_drive_min_exact = 0.0
        day_km_exact = 0.0
        day_edge_ids: List[str] = []
        day_arrivals: Dict[str, str] = {nodes[0]: current_dt.isoformat()}

        if not route_nodes_all or route_nodes_all[-1] != nodes[0]:
            route_nodes_all.append(nodes[0])

        # Check start node sacred / permit
        for init_node in (nodes[0],):
            p_info = places.get(init_node) or {}
            if (
                init_node in sacred_nodes_input
                or node_types.get(init_node) == "sacred"
                or p_info.get("type") == "sacred"
                or p_info.get("sacred") is True
            ):
                add_factor("sacred_site_rules", init_node, day_num, {"place_id": init_node})
            if init_node in permit_zones_input or p_info.get("permit_required") is True:
                add_factor("permit_required", init_node, day_num, {"zone": init_node})

        # Traverse mandatory node pairs for this day
        for i in range(len(nodes) - 1):
            u, v = nodes[i], nodes[i + 1]
            sp = graph.shortest_path(u, v)
            if sp is None:
                missing_route = [f"route:{u}->{v}"]
                s_ru, s_kk, s_en = _build_trilingual_summary("insufficient_data", [], [], mit_by_code, 0, 0, missing_route)
                return {
                    "trip_id": trip_id,
                    "risk": "insufficient_data",
                    "missing_fields": missing_route,
                    "segments": segments_out,
                    "factors": [],
                    "mitigations": [],
                    "summary_ru": s_ru,
                    "summary_kk": s_kk,
                    "summary_en": s_en,
                    "data_as_of": DATA_AS_OF,
                }
            leg_km, leg_edges = sp
            leg_drive_min = sum(e.drive_min for e in leg_edges)
            day_km_exact += leg_km
            day_drive_min_exact += leg_drive_min
            total_km_exact += leg_km
            total_drive_min_exact += leg_drive_min

            segments_out.append({
                "id": f"{u}-{v}",
                "day": day_num,
                "distance_km": _clean_num(leg_km, 1),
                "drive_min": int(round(leg_drive_min)),
                "edges": [e.id for e in leg_edges],
            })

            for edge in leg_edges:
                traversed_edges.append((day_num, edge))
                day_edge_ids.append(edge.id)
                route_nodes_all.append(edge.end_node)
                current_dt = current_dt + timedelta(minutes=edge.drive_min)
                day_arrivals[edge.end_node] = current_dt.isoformat()

                w_edge = _get_weather(trip, day_obj, edge.id)
                rain = w_edge.get("rain_72h_mm") or 0.0
                gust = w_edge.get("gust_m_s") or 0.0
                temp = w_edge.get("temp_c") or 0.0

                # Factor: sor_wet (strictly > 5 mm)
                if edge.sor and rain > 5.0:
                    add_factor("sor_wet", edge.id, day_num, {"rain_72h_mm": _clean_num(rain, 1)})

                # Factor: vehicle_mismatch
                if edge.requires_4wd and not is_4wd:
                    add_factor("vehicle_mismatch", edge.id, day_num, {"drive": drive_type, "requires_4wd": True})

                # Factor: single_vehicle_offroad
                if vehicles_count == 1 and edge.offroad and edge.no_coverage:
                    add_factor(
                        "single_vehicle_offroad",
                        edge.id,
                        day_num,
                        {"vehicles": vehicles_count, "offroad": True, "no_coverage": True},
                    )

                # Factor: wind_dust (strictly > 15 m/s on open_terrain)
                if edge.open_terrain and gust > 15.0:
                    add_factor("wind_dust", edge.id, day_num, {"gust_m_s": _clean_num(gust, 1)})

                # Factor: permit_required on edge
                if edge.restricted or edge.id in permit_zones_input:
                    add_factor("permit_required", edge.id, day_num, {"restricted": True})

                # Factor: heat_water (strictly temp > 38 and water < 5)
                if temp > 38.0 and water_per_person_day < 5.0:
                    add_factor(
                        "heat_water",
                        f"day-{day_num}",
                        day_num,
                        {
                            "temp_c": _clean_num(temp, 1),
                            "water_l_per_person_day": _clean_num(water_per_person_day, 2),
                        },
                    )

                # Check intermediate/end node sacred / permit
                end_n = edge.end_node
                p_info = places.get(end_n) or {}
                if (
                    end_n in sacred_nodes_input
                    or node_types.get(end_n) == "sacred"
                    or p_info.get("type") == "sacred"
                    or p_info.get("sacred") is True
                ):
                    add_factor("sacred_site_rules", end_n, day_num, {"place_id": end_n})
                if end_n in permit_zones_input or p_info.get("permit_required") is True:
                    add_factor("permit_required", end_n, day_num, {"zone": end_n})

            # Apply stops at node v (before checking next leg; arrival at v is BEFORE stop duration)
            arrival_v_dt = current_dt
            v_stops = stops_by_node.get(v, [])
            is_overnight_stop = any(
                str(s.get("type", "")).lower() in ("camp", "overnight", "sleep", "settlement", "village")
                for s in v_stops
            )
            v_place = places.get(v) or {}
            is_settlement_or_camp = (
                node_types.get(v) in ("settlement", "village", "town", "camp", "overnight", "poselok")
                or v_place.get("type") in ("settlement", "camp")
                or is_overnight_stop
            )
            explicit_nws = day_nw.get(v) or trip_night_windows.get(v) or []

            # Factor: after_sunset (strict open interval sunset_at < arrival < next_sunrise_at)
            if explicit_nws:
                for nw in explicit_nws:
                    s_at = _parse_dt(nw["sunset_at"])
                    sr_at = _parse_dt(nw["next_sunrise_at"])
                    if s_at < arrival_v_dt < sr_at:
                        add_factor(
                            "after_sunset",
                            v,
                            day_num,
                            {
                                "arrival_at": arrival_v_dt.isoformat(),
                                "sunset_at": s_at.isoformat(),
                                "next_sunrise_at": sr_at.isoformat(),
                            },
                        )
            elif is_settlement_or_camp or (i == len(nodes) - 2):
                # Astronomical fallback for overnight/settlement destination
                lon, lat = graph.node_coords.get(v, (51.17, 43.65))
                if v_place.get("coordinates") and len(v_place["coordinates"]) >= 2:
                    lon, lat = float(v_place["coordinates"][0]), float(v_place["coordinates"][1])
                for cand_date in (arrival_v_dt.date() - timedelta(days=1), arrival_v_dt.date()):
                    s_at, sr_at = compute_night_window(cand_date, lon=lon, lat=lat, tz=TZ_AKTAU)
                    if s_at < arrival_v_dt < sr_at:
                        add_factor(
                            "after_sunset",
                            v,
                            day_num,
                            {
                                "arrival_at": arrival_v_dt.isoformat(),
                                "sunset_at": s_at.isoformat(),
                                "next_sunrise_at": sr_at.isoformat(),
                                "method": "noaa_solar",
                            },
                        )
                        break

            # Add stop durations to current_dt
            for st in v_stops:
                dur = float(st.get("duration_min") or 0.0)
                if dur > 0:
                    current_dt = current_dt + timedelta(minutes=dur)

        # Check all stops & camps of this day for cliff_camp (< 30 m strictly)
        for st in list(stops_list) + list(day_obj.get("camps") or []):
            if not isinstance(st, dict):
                continue
            dist_cliff = st.get("distance_to_cliff_m")
            if dist_cliff is not None and float(dist_cliff) < 30.0:
                loc_id = str(st.get("id") or st.get("node") or f"camp-day-{day_num}")
                add_factor(
                    "cliff_camp",
                    loc_id,
                    day_num,
                    {"distance_to_cliff_m": _clean_num(float(dist_cliff), 1)},
                )

        # Day-level weather check for heat_water (even if no edge-specific weather)
        w_day = _get_weather(trip, day_obj, None)
        if (w_day.get("temp_c") or 0.0) > 38.0 and water_per_person_day < 5.0:
            add_factor(
                "heat_water",
                f"day-{day_num}",
                day_num,
                {
                    "temp_c": _clean_num(float(w_day["temp_c"]), 1),
                    "water_l_per_person_day": _clean_num(water_per_person_day, 2),
                },
            )

        # Factor: long_drive (strictly > 480 min per day, excluding stops)
        if day_drive_min_exact > 480.0:
            add_factor(
                "long_drive",
                f"day-{day_num}",
                day_num,
                {"drive_min": int(round(day_drive_min_exact))},
            )

        day_summaries.append({
            "day": day_num,
            "start_at": start_dt.isoformat(),
            "arrival_at": current_dt.isoformat(),
            "distance_km": _clean_num(day_km_exact, 1),
            "drive_min": int(round(day_drive_min_exact)),
            "arrivals": day_arrivals,
        })

    # Top-level camps list (if provided outside days)
    for camp in trip.get("camps") or []:
        if not isinstance(camp, dict):
            continue
        dist_cliff = camp.get("distance_to_cliff_m")
        if dist_cliff is not None and float(dist_cliff) < 30.0:
            c_day = int(camp.get("day", 1))
            loc_id = str(camp.get("id") or camp.get("node") or f"camp-{c_day}")
            add_factor(
                "cliff_camp",
                loc_id,
                c_day,
                {"distance_to_cliff_m": _clean_num(float(dist_cliff), 1)},
            )

    # Fuel intervals across the entire trip (Section 4.3: multi-day does NOT reset fuel)
    fuel_intervals_info: List[Dict[str, Any]] = []
    if traversed_edges:
        avail_range = full_range_km * fuel_fraction
        interval_start_node = traversed_edges[0][1].start_node
        interval_km = 0.0
        interval_end_node = interval_start_node
        interval_end_day = traversed_edges[0][0]

        for idx, (d_num, edge) in enumerate(traversed_edges):
            interval_km += edge.length_km
            interval_end_node = edge.end_node
            interval_end_day = d_num

            is_last = idx == len(traversed_edges) - 1
            at_fuel = (edge.end_node in available_fuel_stations) and not is_last

            if at_fuel or is_last:
                seg_label = f"{interval_start_node}-{interval_end_node}"
                fuel_intervals_info.append({
                    "segment": seg_label,
                    "day": interval_end_day,
                    "distance_km": _clean_num(interval_km, 1),
                    "available_range_km": _clean_num(avail_range, 1),
                    "threshold_km": _clean_num(0.80 * avail_range, 1),
                })
                # Strictly > 80% of available range (before rounding!)
                if interval_km > 0.80 * avail_range:
                    add_factor(
                        "fuel_gap",
                        seg_label,
                        interval_end_day,
                        {
                            "distance_km": _clean_num(interval_km, 1),
                            "available_range_km": _clean_num(avail_range, 1),
                        },
                    )
                if at_fuel:
                    avail_range = full_range_km
                    interval_start_node = edge.end_node
                    interval_km = 0.0

    # Contiguous no-coverage intervals across the trip (Section 4.3 & 4.5)
    if traversed_edges:
        nc_km = 0.0
        nc_min = 0.0
        nc_start: Optional[str] = None
        nc_end: Optional[str] = None
        nc_end_day = 1
        nc_edges: List[str] = []

        def flush_nc() -> None:
            nonlocal nc_km, nc_min, nc_start, nc_end, nc_edges
            if nc_edges and (nc_km > 100.0 or nc_min > 120.0):
                seg_id = nc_edges[0] if len(nc_edges) == 1 else f"{nc_start}-{nc_end}"
                add_factor(
                    "no_coverage_long",
                    seg_id,
                    nc_end_day,
                    {
                        "distance_km": _clean_num(nc_km, 1),
                        "drive_min": int(round(nc_min)),
                    },
                )
            nc_km = 0.0
            nc_min = 0.0
            nc_start = None
            nc_end = None
            nc_edges = []

        for d_num, edge in traversed_edges:
            if edge.no_coverage:
                if nc_start is None:
                    nc_start = edge.start_node
                nc_km += edge.length_km
                nc_min += edge.drive_min
                nc_end = edge.end_node
                nc_end_day = d_num
                nc_edges.append(edge.id)
            else:
                flush_nc()
        flush_nc()

    # Determine overall risk level (Section 4.6)
    factor_codes = {f["code"] for f in factors_raw}
    if (
        bool({"fuel_gap", "sor_wet", "vehicle_mismatch"} & factor_codes)
        or ("no_coverage_long" in factor_codes and "single_vehicle_offroad" in factor_codes)
    ):
        risk = "red"
    elif bool(factor_codes - {"sacred_site_rules"}):
        risk = "yellow"
    else:
        risk = "green"

    # Build deduplicated mitigations (same mitigation for same place counted once per trip)
    mitigations_out: List[Dict[str, Any]] = []
    seen_mits: Set[Tuple[str, str]] = set()
    for f in factors_raw:
        f_code = f["code"]
        loc = f["segment"]
        rows = mit_by_factor.get(f_code)
        m_codes = [r["code"] for r in rows] if rows else [FACTOR_TO_DEFAULT_MITIGATION[f_code]]
        for mc in m_codes:
            m_key = (mc, loc)
            if m_key not in seen_mits:
                seen_mits.add(m_key)
                m_entry: Dict[str, Any] = {"code": mc}
                if loc:
                    m_entry["segment"] = loc
                row = mit_by_code.get(mc)
                if row:
                    m_entry["text_ru"] = row.get("text_ru", "")
                    m_entry["text_kk"] = row.get("text_kk", "")
                    m_entry["text_en"] = row.get("text_en", "")
                mitigations_out.append(m_entry)

    # Bonus (Section 4.1): check if a safer alternative exists when risk is red
    safe_alternative: Optional[Dict[str, Any]] = None
    if risk == "red" and len(days) == 1 and len(days[0]["nodes"]) == 2:
        u0, v0 = str(days[0]["nodes"][0]), str(days[0]["nodes"][1])
        w0 = _get_weather(trip, days[0], None)
        rain0 = w0.get("rain_72h_mm") or 0.0

        def risk_penalty(e: Edge) -> float:
            pen = 0.0
            if e.sor and rain0 > 5.0:
                pen += 5000.0
            if e.requires_4wd and not is_4wd:
                pen += 5000.0
            if vehicles_count == 1 and e.offroad and e.no_coverage:
                pen += 2000.0
            if e.restricted:
                pen += 1000.0
            return pen

        alt = graph.shortest_path(u0, v0, edge_penalty_fn=risk_penalty)
        if alt is not None:
            _, alt_edges = alt
            orig_ids = [e.id for _, e in traversed_edges]
            alt_ids = [e.id for e in alt_edges]
            if alt_ids != orig_ids:
                alt_km = sum(e.length_km for e in alt_edges)
                alt_min = sum(e.drive_min for e in alt_edges)
                safe_alternative = {
                    "edges": alt_ids,
                    "distance_km": _clean_num(alt_km, 1),
                    "drive_min": int(round(alt_min)),
                }

    s_ru, s_kk, s_en = _build_trilingual_summary(
        risk, factors_raw, mitigations_out, mit_by_code, total_km_exact, total_drive_min_exact
    )

    result: Dict[str, Any] = {
        "trip_id": trip_id,
        "risk": risk,
        "segments": segments_out,
        "factors": factors_raw,
        "mitigations": mitigations_out,
        "summary_ru": s_ru,
        "summary_kk": s_kk,
        "summary_en": s_en,
        "calc_details": {
            "total_distance_km": _clean_num(total_km_exact, 1),
            "total_drive_min": int(round(total_drive_min_exact)),
            "water_l_per_person_day": _clean_num(water_per_person_day, 2),
            "fuel_intervals": fuel_intervals_info,
            "days": day_summaries,
            "route_nodes": route_nodes_all,
            "range_note": "Запас хода — конкурсное приближение; учитывайте рельеф, песок и ветер.",
            "data_as_of": DATA_AS_OF,
        },
    }
    if safe_alternative:
        result["safe_alternative"] = safe_alternative
    return result
