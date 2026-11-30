"""Integration tests for the offline FastAPI web demo."""

from __future__ import annotations

from fastapi.testclient import TestClient

from safetrip.web import app

client = TestClient(app)


def test_web_end_to_end():
    assert client.get("/").status_code == 200
    meta = client.get("/api/meta").json()
    assert meta["offline"] is True
    assert meta["places_count"] >= 100

    geo = client.get("/api/map").json()
    assert len(geo["roads"]["features"]) > 0
    assert len(geo["sor"]["features"]) > 0

    assess_resp = client.post("/api/assess", json={
        "trip_id": "WEB-1",
        "days": [{"day": 1, "nodes": ["AKTAU", "ZHANAOZEN", "BOZZHYRA"], "start_at": "2026-11-28T09:00:00+05:00", "stops": []}],
        "vehicle": {"drive": "4WD", "full_range_km": 500, "fuel_fraction": 0.9},
        "vehicles": 1, "people": 2, "water_l": 15,
        "weather": {"temp_c": 18, "gust_m_s": 5, "rain_72h_mm": 8},
        "available_fuel_stations": ["ZHANAOZEN"],
    })
    assert assess_resp.status_code == 200
    assert assess_resp.json()["risk"] == "red"

    ask_resp = client.post("/api/ask", json={
        "qid": "Q-WEB-1", "lang": "ru", "question": "Какие правила посещения в Бекет-Ата?",
    })
    assert ask_resp.status_code == 200
    ans = ask_resp.json()
    assert ans["abstained"] is False
    assert "kb:place:BEKET_ATA#rules" in ans["citations"]

    src_resp = client.get("/api/source", params={"ref": "kb:place:BEKET_ATA#rules"})
    assert src_resp.status_code == 200
    assert src_resp.json()["place_id"] == "BEKET_ATA"

    sos_resp = client.post("/api/sos", json={
        "lat": 43.4160, "lon": 54.0725, "people": 2, "vehicle": "Hilux 4WD",
        "water_l": 5, "incident": "Застряли в солончаке",
    })
    assert sos_resp.status_code == 200
    sos = sos_resp.json()
    assert sos["ready"] is True
    assert sos["length"] <= 160
    assert sos["sos_text"].isascii()
