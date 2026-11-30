"""Exact verification of Section 5.1 (T-001) and every Appendix A control & boundary case."""

from __future__ import annotations

from pathlib import Path

from safetrip.assess import assess_trip
from safetrip.assistant import OfflineAssistant
from safetrip.data_loader import load_mitigations, load_mitigations_by_code, load_places
from safetrip.geo import Edge, RoadGraph
from safetrip.sos import generate_sos_message


def _make_t001_graph() -> RoadGraph:
    return RoadGraph([
        Edge(id="E1", start_node="A", end_node="B", length_km=60.0, surface="асфальт"),
        Edge(id="E2", start_node="B", end_node="C", length_km=30.0, surface="грунт"),
    ])


def _make_t001_trip(full_range_km: float = 200.0, fuel_fraction: float = 0.5) -> dict:
    return {
        "trip_id": "T-001",
        "days": [
            {
                "day": 1,
                "nodes": ["A", "C"],
                "start_at": "2026-11-28T14:00:00+05:00",
                "stops": [],
                "night_windows": [
                    {
                        "node": "C",
                        "sunset_at": "2026-11-28T17:00:00+05:00",
                        "next_sunrise_at": "2026-11-29T08:00:00+05:00",
                    }
                ],
            }
        ],
        "vehicle": {"drive": "4WD", "full_range_km": full_range_km, "fuel_fraction": fuel_fraction},
        "vehicles": 1,
        "people": 2,
        "water_l": 12,
        "weather": {"temp_c": 18, "gust_m_s": 3, "rain_72h_mm": 0},
    }


def test_t001_assess_and_ask():
    g = _make_t001_graph()
    trip = _make_t001_trip(full_range_km=200.0, fuel_fraction=0.5)
    res = assess_trip(trip, g, mit_by_factor=load_mitigations(), mit_by_code=load_mitigations_by_code())

    assert res["trip_id"] == "T-001"
    assert res["risk"] == "red"
    assert res["segments"][0]["id"] == "A-C"
    assert res["segments"][0]["distance_km"] == 90
    assert res["segments"][0]["drive_min"] == 120
    assert len(res["factors"]) == 1
    assert res["factors"][0]["code"] == "fuel_gap"
    assert res["factors"][0]["segment"] == "A-C"
    assert res["factors"][0]["day"] == 1
    assert res["factors"][0]["evidence"] == {"distance_km": 90, "available_range_km": 100}
    assert any(m["code"] == "fuel_at_start" for m in res["mitigations"])

    assistant = OfflineAssistant(g, places={}, trips_by_id={"T-001": trip})
    ans = assistant.answer({
        "qid": "Q-001",
        "lang": "ru",
        "question": "Успею ли до заката?",
        "context": {"trip_id": "T-001", "node": "A", "target": "C", "now": "2026-11-28T14:00:00+05:00"},
    })
    assert ans["abstained"] is False
    assert "16:00" in ans["answer"]
    assert "calc:T-001#route" in ans["citations"]


def test_fuel_exactly_80_percent_is_green():
    g = _make_t001_graph()
    # 112.5 km available -> 80% is 90.0 km -> exact equality does NOT trigger fuel_gap
    trip = _make_t001_trip(full_range_km=225.0, fuel_fraction=0.5)
    res = assess_trip(trip, g)
    assert res["risk"] == "green"
    assert res["factors"] == []


def test_sor_wet_boundary_5mm_vs_6mm():
    g = RoadGraph([
        Edge(id="S", start_node="A", end_node="B", length_km=20.0, surface="грунт", sor=True),
    ])
    base_trip = {
        "trip_id": "T-SOR",
        "days": [{"day": 1, "nodes": ["A", "B"], "start_at": "2026-11-28T10:00:00+05:00", "stops": []}],
        "vehicle": {"drive": "4WD", "full_range_km": 400, "fuel_fraction": 1.0},
        "vehicles": 2, "people": 2, "water_l": 12,
        "weather": {"temp_c": 18, "gust_m_s": 3, "rain_72h_mm": 5.0},
    }
    res5 = assess_trip(base_trip, g)
    assert res5["risk"] == "green"
    assert not any(f["code"] == "sor_wet" for f in res5["factors"])

    base_trip["weather"]["rain_72h_mm"] = 6.0
    res6 = assess_trip(base_trip, g)
    assert res6["risk"] == "red"
    assert any(f["code"] == "sor_wet" and f["segment"] == "S" for f in res6["factors"])


def test_after_sunset_midnight_and_exact_boundary():
    g = RoadGraph([
        Edge(id="E1", start_node="A", end_node="C", length_km=60.0, surface="асфальт"),  # 60 min
    ])
    # Start 23:30 -> arrival 00:30 next day (inside 17:00..08:00) -> after_sunset, yellow
    trip_night = {
        "trip_id": "T-NIGHT",
        "days": [{
            "day": 1, "nodes": ["A", "C"], "start_at": "2026-11-28T23:30:00+05:00", "stops": [],
            "night_windows": [{"node": "C", "sunset_at": "2026-11-28T17:00:00+05:00", "next_sunrise_at": "2026-11-29T08:00:00+05:00"}],
        }],
        "vehicle": {"drive": "4WD", "full_range_km": 400, "fuel_fraction": 1.0},
        "vehicles": 2, "people": 2, "water_l": 12,
        "weather": {"temp_c": 15, "gust_m_s": 3, "rain_72h_mm": 0},
    }
    res_night = assess_trip(trip_night, g)
    assert res_night["risk"] == "yellow"
    assert any(f["code"] == "after_sunset" for f in res_night["factors"])

    # Start 16:00 -> arrival exactly 17:00 -> NOT after_sunset
    trip_exact = dict(trip_night)
    trip_exact["days"] = [dict(trip_night["days"][0], start_at="2026-11-28T16:00:00+05:00")]
    res_exact = assess_trip(trip_exact, g)
    assert res_exact["risk"] == "green"
    assert not any(f["code"] == "after_sunset" for f in res_exact["factors"])


def test_single_vehicle_offroad_plus_no_coverage_long_is_red():
    g = RoadGraph([
        Edge(id="OFF1", start_node="A", end_node="B", length_km=120.0, surface="бездорожье", offroad=True, no_coverage=True),
    ])
    trip = {
        "trip_id": "T-OFF",
        "days": [{"day": 1, "nodes": ["A", "B"], "start_at": "2026-06-01T08:00:00+05:00", "stops": []}],
        "vehicle": {"drive": "4WD", "full_range_km": 500, "fuel_fraction": 1.0},
        "vehicles": 1, "people": 2, "water_l": 15,
        "weather": {"temp_c": 22, "gust_m_s": 5, "rain_72h_mm": 0},
    }
    res = assess_trip(trip, g)
    codes = {f["code"] for f in res["factors"]}
    assert "no_coverage_long" in codes
    assert "single_vehicle_offroad" in codes
    assert res["risk"] == "red"


def test_cliff_camp_30m_vs_29m():
    g = RoadGraph([Edge(id="E1", start_node="A", end_node="B", length_km=30.0, surface="асфальт")])
    base = {
        "trip_id": "T-CLIFF",
        "days": [{"day": 1, "nodes": ["A", "B"], "start_at": "2026-06-01T10:00:00+05:00", "stops": [{"node": "B", "type": "camp", "distance_to_cliff_m": 30}]}],
        "vehicle": {"drive": "4WD", "full_range_km": 400, "fuel_fraction": 1.0},
        "vehicles": 2, "people": 2, "water_l": 15,
        "weather": {"temp_c": 20, "gust_m_s": 5, "rain_72h_mm": 0},
    }
    assert assess_trip(base, g)["risk"] == "green"
    base["days"][0]["stops"][0]["distance_to_cliff_m"] = 29
    res29 = assess_trip(base, g)
    assert res29["risk"] == "yellow"
    assert any(f["code"] == "cliff_camp" for f in res29["factors"])


def test_sacred_site_only_is_green():
    places = load_places()
    g = RoadGraph([Edge(id="E1", start_node="SENEK", end_node="BEKET_ATA", length_km=40.0, surface="грейдер")])
    trip = {
        "trip_id": "T-SACRED",
        "days": [{"day": 1, "nodes": ["SENEK", "BEKET_ATA"], "start_at": "2026-06-01T10:00:00+05:00", "stops": []}],
        "vehicle": {"drive": "4WD", "full_range_km": 400, "fuel_fraction": 1.0},
        "vehicles": 2, "people": 2, "water_l": 15,
        "weather": {"temp_c": 20, "gust_m_s": 5, "rain_72h_mm": 0},
    }
    res = assess_trip(trip, g, places=places)
    assert res["risk"] == "green"
    assert [f["code"] for f in res["factors"]] == ["sacred_site_rules"]


def test_lexicographic_tie_breaking_and_insufficient_data():
    g = RoadGraph([
        Edge(id="E_B", start_node="A", end_node="X", length_km=10.0, surface="асфальт"),
        Edge(id="E_C", start_node="X", end_node="Z", length_km=10.0, surface="асфальт"),
        Edge(id="E_A", start_node="A", end_node="Y", length_km=10.0, surface="асфальт"),
        Edge(id="E_D", start_node="Y", end_node="Z", length_km=10.0, surface="асфальт"),
    ])
    dist, edges = g.shortest_path("A", "Z")
    assert dist == 20.0
    assert [e.id for e in edges] == ["E_A", "E_D"]

    bad_trip = {"trip_id": "T-MISS", "days": [{"day": 1, "nodes": ["A", "Z"], "start_at": "2026-06-01T10:00:00+05:00"}]}
    res = assess_trip(bad_trip, g)
    assert res["risk"] == "insufficient_data"
    assert "vehicle" in res["missing_fields"]


def test_abstention_trilingual_and_partial_and_nearest_fuel_tie():
    places = load_places()
    g = RoadGraph([
        Edge(id="E1", start_node="N0", end_node="F_B", length_km=15.0, surface="асфальт"),
        Edge(id="E2", start_node="N0", end_node="F_A", length_km=15.0, surface="асфальт"),
    ])
    assistant = OfflineAssistant(g, places=places)

    for lang, q in (
        ("ru", "Есть ли Wi-Fi на Бозжыре?"),
        ("kk", "Бозжырада Wi-Fi бар ма?"),
        ("en", "Is there Wi-Fi at Bozzhyra?"),
    ):
        ans = assistant.answer({"qid": f"Q-{lang}", "lang": lang, "question": q})
        assert ans["abstained"] is True
        assert ans["citations"] == []

    # Partial abstention: rules exist, ticket price does not -> abstained=False, cites rules
    part = assistant.answer({"qid": "Q-PART", "lang": "ru", "question": "Какие правила в Бекет-Ата и сколько стоит билет?"})
    assert part["abstained"] is False
    assert "kb:place:BEKET_ATA#rules" in part["citations"]

    # Nearest fuel tie-break: F_A < F_B
    nf = assistant.answer({
        "qid": "Q-FUEL", "lang": "ru", "question": "Где ближайшая заправка?",
        "context": {"trip_id": "T-1", "node": "N0", "available_fuel_stations": ["F_B", "F_A"]},
    })
    assert nf["abstained"] is False
    assert "F_A" in nf["answer"]


def test_sos_generator(tmp_path: Path):
    miss = generate_sos_message(None, None, 2, "LC200 4WD", 5, "Увязли в солончаке")
    assert miss["ready"] is False
    assert miss["status"] == "coordinates_required"

    chk = tmp_path / "checkin.json"
    ok = generate_sos_message(
        43.4160, 54.0725, 3, "Toyota Hilux 4WD", 6.0,
        "Застряли в солончаке у Бозжыры после дождя, нужна помощь",
        return_deadline="2026-11-29T20:00:00+05:00",
        checkin_file=chk,
    )
    assert ok["ready"] is True
    assert ok["length"] <= 160
    assert ok["sos_text"].isascii()
    assert chk.exists()
