"""Live weather hint for the trip form (Open-Meteo forecast API).

The assessment engine is NOT touched: this only pre-fills temp_c / gust_m_s / rain_72h_mm, which the tourist
can still edit.  Rules:
  * SAFETRIP_OFFLINE=1 -> no network at all, {"ok": False, "reason": "offline"};
  * any error / timeout / bad payload -> {"ok": False, "reason": ...}, never an exception;
  * cache 30 min: in memory + data/local/weather_cache.json (survives a restart).

Parsing (`parse_forecast`) is a pure function, separate from HTTP (`fetch_weather`).
Open-Meteo hourly `precipitation` at time T is the sum over the preceding hour (T-1h, T], times are local
(timezone=Asia/Aqtau, UTC+5).
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional

import requests

from .kb import DATA_DIR

TZ_AQTAU = timezone(timedelta(hours=5))
URL = ("https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
       "&hourly=precipitation,wind_gusts_10m,temperature_2m&past_days=3&forecast_days=2"
       "&timezone=Asia%2FAqtau&wind_speed_unit=ms")
TIMEOUT_S = 6.0
TTL_S = 30 * 60
CACHE_FILE: Path = DATA_DIR / "local" / "weather_cache.json"

_MEM: Dict[str, Dict[str, Any]] = {}
_LOCK = threading.Lock()


def _key(lat: float, lon: float) -> str:
    return f"{lat:.2f},{lon:.2f}"


def _num(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None  # drop NaN


def parse_forecast(payload: Dict[str, Any], now: datetime, lat: float, lon: float) -> Dict[str, Any]:
    """Open-Meteo JSON -> trip-form values.  Pure: no I/O, `now` is injected.

    rain_72h_mm = sum of hourly precipitation labelled (now_hour-71h .. now_hour], i.e. the 72 elapsed hours;
    gust_m_s    = max wind_gusts_10m over [now_hour, now_hour+24h);
    temp_c      = temperature_2m at now_hour.
    Raises ValueError on a payload that cannot give all three numbers.
    """
    h = (payload or {}).get("hourly") or {}
    times, prec, gust, temp = h.get("time"), h.get("precipitation"), h.get("wind_gusts_10m"), h.get("temperature_2m")
    if not (isinstance(times, list) and isinstance(prec, list) and isinstance(gust, list) and isinstance(temp, list)):
        raise ValueError("hourly arrays missing")
    if not (len(times) == len(prec) == len(gust) == len(temp)) or not times:
        raise ValueError("hourly arrays length mismatch")
    now_local = now.astimezone(TZ_AQTAU) if now.tzinfo else now.replace(tzinfo=TZ_AQTAU)
    now_hour = now_local.replace(minute=0, second=0, microsecond=0, tzinfo=None)
    rain_from, gust_to = now_hour - timedelta(hours=71), now_hour + timedelta(hours=24)

    rain_sum, rain_n, gusts, temp_now = 0.0, 0, [], None
    for i, ts in enumerate(times):
        try:
            t = datetime.fromisoformat(str(ts)).replace(tzinfo=None)
        except ValueError:
            continue
        if rain_from <= t <= now_hour:
            p = _num(prec[i])
            if p is not None:
                rain_sum += max(p, 0.0)
                rain_n += 1
        if now_hour <= t < gust_to:
            g = _num(gust[i])
            if g is not None:
                gusts.append(g)
        if t == now_hour:
            temp_now = _num(temp[i])
    if temp_now is None:
        raise ValueError("no temperature for the current hour")
    if not gusts:
        raise ValueError("no wind gusts for the next 24 h")
    if rain_n == 0:
        raise ValueError("no precipitation for the past 72 h")
    return {
        "ok": True,
        "temp_c": int(round(temp_now)),
        "gust_m_s": int(round(max(gusts))),
        "rain_72h_mm": round(rain_sum, 1),
        "fetched_at": now_local.replace(microsecond=0).isoformat(),
        "source": "open-meteo",
        "lat": lat,
        "lon": lon,
    }


def _load_file() -> Dict[str, Any]:
    try:
        data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_file(key: str, entry: Dict[str, Any]) -> None:
    try:
        data = _load_file()
        now = time.time()
        data = {k: v for k, v in data.items() if isinstance(v, dict) and now - float(v.get("ts", 0)) < TTL_S}
        data[key] = entry
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, CACHE_FILE)
    except Exception:
        pass  # cache is best-effort


def _cached(key: str) -> Optional[Dict[str, Any]]:
    now = time.time()
    entry = _MEM.get(key)
    if entry is None:
        entry = _load_file().get(key)
        if isinstance(entry, dict):
            _MEM[key] = entry
    if isinstance(entry, dict) and isinstance(entry.get("data"), dict) and 0 <= now - float(entry.get("ts", 0)) < TTL_S:
        return dict(entry["data"])
    return None


def clear_cache() -> None:
    with _LOCK:
        _MEM.clear()


def fetch_weather(lat: float, lon: float, *, now_fn: Callable[[], datetime] = lambda: datetime.now(TZ_AQTAU),
                  http_get: Optional[Callable[..., Any]] = None) -> Dict[str, Any]:
    """Weather for (lat, lon); never raises.  Offline -> ok=false without touching the network."""
    try:
        lat, lon = round(float(lat), 4), round(float(lon), 4)
        if os.environ.get("SAFETRIP_OFFLINE") == "1":
            return {"ok": False, "reason": "offline"}
        key = _key(lat, lon)
        with _LOCK:
            hit = _cached(key)
        if hit is not None:
            hit["cached"] = True
            return hit
        get = http_get or requests.get
        r = get(URL.format(lat=lat, lon=lon), timeout=TIMEOUT_S)
        if getattr(r, "status_code", 200) != 200:
            return {"ok": False, "reason": f"http_{getattr(r, 'status_code', '?')}"}
        data = parse_forecast(r.json(), now_fn(), lat, lon)
        with _LOCK:
            entry = {"ts": time.time(), "data": data}
            _MEM[key] = entry
            _save_file(key, entry)
        return dict(data, cached=False)
    except requests.Timeout:
        return {"ok": False, "reason": "timeout"}
    except requests.RequestException as e:
        return {"ok": False, "reason": "network: " + type(e).__name__}
    except ValueError as e:
        return {"ok": False, "reason": "bad_response: " + str(e)[:120]}
    except Exception as e:  # noqa: BLE001 - contract: never raise
        return {"ok": False, "reason": "error: " + type(e).__name__}
