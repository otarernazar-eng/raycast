"""Live weather (safetrip/weather.py + GET /api/weather).  No network: HTTP is always mocked.

Run: python -m unittest tests.test_weather   (or discover -s tests)
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from safetrip import weather  # noqa: E402

try:
    from fastapi.testclient import TestClient
except Exception:  # httpx missing
    TestClient = None  # type: ignore[assignment]

NOW = datetime(2026, 12, 1, 14, 37, tzinfo=weather.TZ_AQTAU)


def sample_payload() -> dict:
    """Open-Meteo-shaped answer: past_days=3 + forecast_days=2 -> 5 days x 24 h, local time, no offset."""
    start = datetime(2026, 11, 28, 0, 0)
    times, prec, gust, temp = [], [], [], []
    for i in range(5 * 24):
        t = start + timedelta(hours=i)
        times.append(t.strftime("%Y-%m-%dT%H:%M"))
        prec.append(0.0)
        gust.append(5.0)
        temp.append(10.0)
    idx = {t: i for i, t in enumerate(times)}
    now_i = idx["2026-12-01T14:00"]
    prec[now_i] = 0.4                      # inside the 72 h window (last elapsed hour)
    prec[now_i - 71] = 2.25                # first hour inside the window
    prec[now_i - 72] = 50.0                # just outside -> ignored
    prec[now_i + 1] = 30.0                 # future -> ignored
    prec[now_i - 10] = None                # gaps are skipped
    temp[now_i] = 7.6
    gust[now_i + 23] = 17.4                # last hour of the next 24 h -> counted
    gust[now_i + 24] = 40.0                # beyond 24 h -> ignored
    gust[now_i - 1] = 30.0                 # past -> ignored
    return {"latitude": 43.6, "longitude": 51.2, "utc_offset_seconds": 18000, "timezone": "Asia/Aqtau",
            "hourly_units": {"precipitation": "mm", "wind_gusts_10m": "m/s", "temperature_2m": "°C"},
            "hourly": {"time": times, "precipitation": prec, "wind_gusts_10m": gust, "temperature_2m": temp}}


class FakeResp:
    def __init__(self, payload: dict, status: int = 200) -> None:
        self._p, self.status_code = payload, status

    def json(self) -> dict:
        return self._p


class WeatherCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for p in (mock.patch.object(weather, "CACHE_FILE", Path(self.tmp.name) / "local" / "weather_cache.json"),
                  mock.patch.dict(os.environ, {"SAFETRIP_OFFLINE": "0"})):
            p.start()
            self.addCleanup(p.stop)
        weather.clear_cache()
        self.addCleanup(weather.clear_cache)

    def test_parse_sample(self) -> None:
        r = weather.parse_forecast(sample_payload(), NOW, 43.6, 51.2)
        self.assertTrue(r["ok"])
        self.assertEqual(r["temp_c"], 8)
        self.assertEqual(r["gust_m_s"], 17)
        self.assertEqual(r["rain_72h_mm"], 2.6)
        self.assertEqual(r["fetched_at"], "2026-12-01T14:37:00+05:00")
        self.assertEqual(r["source"], "open-meteo")
        self.assertEqual((r["lat"], r["lon"]), (43.6, 51.2))

    def test_parse_garbage_raises_valueerror(self) -> None:
        for bad in ({}, {"hourly": {"time": []}}, {"hourly": {"time": ["x"], "precipitation": [1],
                                                              "wind_gusts_10m": [1], "temperature_2m": [1]}}):
            with self.assertRaises(ValueError):
                weather.parse_forecast(bad, NOW, 43.6, 51.2)

    def test_fetch_ok_and_url(self) -> None:
        get = mock.Mock(return_value=FakeResp(sample_payload()))
        r = weather.fetch_weather(43.6, 51.2, now_fn=lambda: NOW, http_get=get)
        self.assertTrue(r["ok"])
        url = get.call_args.args[0]
        self.assertIn("latitude=43.6&longitude=51.2", url)
        self.assertIn("past_days=3&forecast_days=2", url)
        self.assertIn("timezone=Asia%2FAqtau&wind_speed_unit=ms", url)
        self.assertEqual(get.call_args.kwargs["timeout"], 6.0)

    def test_timeout_is_ok_false(self) -> None:
        with mock.patch.object(weather.requests, "get", side_effect=requests.Timeout("slow")):
            r = weather.fetch_weather(43.6, 51.2, now_fn=lambda: NOW)
        self.assertEqual(r, {"ok": False, "reason": "timeout"})

    def test_any_error_is_ok_false(self) -> None:
        for side in (requests.ConnectionError("down"), RuntimeError("boom")):
            weather.clear_cache()
            with mock.patch.object(weather.requests, "get", side_effect=side):
                r = weather.fetch_weather(43.6, 51.2, now_fn=lambda: NOW)
            self.assertFalse(r["ok"])
            self.assertIn("reason", r)
        r = weather.fetch_weather(43.6, 51.2, now_fn=lambda: NOW, http_get=lambda *a, **k: FakeResp({}, 500))
        self.assertEqual(r, {"ok": False, "reason": "http_500"})

    def test_offline_never_calls_http(self) -> None:
        get = mock.Mock(return_value=FakeResp(sample_payload()))
        with mock.patch.dict(os.environ, {"SAFETRIP_OFFLINE": "1"}), \
                mock.patch.object(weather.requests, "get", get):
            r = weather.fetch_weather(43.6, 51.2, now_fn=lambda: NOW)
            r2 = weather.fetch_weather(43.6, 51.2, now_fn=lambda: NOW, http_get=get)
        self.assertEqual(r, {"ok": False, "reason": "offline"})
        self.assertFalse(r2["ok"])
        get.assert_not_called()

    def test_cache_memory_and_file(self) -> None:
        get = mock.Mock(return_value=FakeResp(sample_payload()))
        r1 = weather.fetch_weather(43.6, 51.2, now_fn=lambda: NOW, http_get=get)
        r2 = weather.fetch_weather(43.6, 51.2, now_fn=lambda: NOW, http_get=get)
        self.assertEqual(get.call_count, 1)
        self.assertFalse(r1["cached"])
        self.assertTrue(r2["cached"])
        self.assertEqual(r1["rain_72h_mm"], r2["rain_72h_mm"])
        self.assertTrue(weather.CACHE_FILE.exists())
        weather.clear_cache()                       # "restart": memory gone, file stays
        r3 = weather.fetch_weather(43.6, 51.2, now_fn=lambda: NOW, http_get=get)
        self.assertEqual(get.call_count, 1)
        self.assertTrue(r3["cached"])

    def test_cache_expires(self) -> None:
        get = mock.Mock(return_value=FakeResp(sample_payload()))
        weather.fetch_weather(43.6, 51.2, now_fn=lambda: NOW, http_get=get)
        with mock.patch.object(weather.time, "time", return_value=weather.time.time() + weather.TTL_S + 1):
            weather.fetch_weather(43.6, 51.2, now_fn=lambda: NOW, http_get=get)
        self.assertEqual(get.call_count, 2)


@unittest.skipIf(TestClient is None, "httpx not installed")
class WeatherApiCase(unittest.TestCase):
    def setUp(self) -> None:
        p = mock.patch.dict(os.environ, {"SAFETRIP_OFFLINE": "1", "SAFETRIP_NO_SEED": "1", "SAFETRIP_SYNC": "0"})
        p.start()
        self.addCleanup(p.stop)
        import main

        self.main = main
        self.client = TestClient(main.app)

    def test_out_of_range_400(self) -> None:
        for q in ("lat=39.9&lon=51", "lat=47.1&lon=51", "lat=43&lon=48.9", "lat=43&lon=57.1", "lat=nan&lon=51"):
            r = self.client.get("/api/weather?" + q)
            self.assertEqual(r.status_code, 400, q)
            self.assertFalse(r.json()["ok"])

    def test_offline_in_range_ok_false_no_http(self) -> None:
        with mock.patch.object(weather.requests, "get") as get:
            r = self.client.get("/api/weather?lat=43.6&lon=51.2")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"ok": False, "reason": "offline"})
        get.assert_not_called()

    def test_online_mocked(self) -> None:
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"SAFETRIP_OFFLINE": "0"}), \
                mock.patch.object(weather, "CACHE_FILE", Path(d) / "weather_cache.json"), \
                mock.patch.object(weather.requests, "get", return_value=FakeResp(sample_payload())), \
                mock.patch.object(self.main, "fetch_weather",
                                  lambda lat, lon: weather.fetch_weather(lat, lon, now_fn=lambda: NOW)):
            weather.clear_cache()
            r = self.client.get("/api/weather?lat=43.6&lon=51.2")
            weather.clear_cache()
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["ok"])
        for k in ("temp_c", "gust_m_s", "rain_72h_mm", "fetched_at", "source", "lat", "lon"):
            self.assertIn(k, body)


if __name__ == "__main__":
    unittest.main()
