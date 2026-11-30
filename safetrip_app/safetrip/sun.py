"""Astronomical sunrise/sunset (NOAA / Almanac algorithm), fully offline.

Used only when a trip does not pass explicit `night_windows`.
Method is documented in README: official zenith 90.833 degrees, local time UTC+5.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Optional, Tuple

TZ_LOCAL = timezone(timedelta(hours=5))
ZENITH = 90.833


def _event(day: date, lat: float, lon: float, rising: bool) -> Optional[datetime]:
    n = day.timetuple().tm_yday
    lng_hour = lon / 15.0
    t = n + ((6 - lng_hour) / 24.0 if rising else (18 - lng_hour) / 24.0)
    m = 0.9856 * t - 3.289
    rad = math.radians
    deg = math.degrees
    lsun = (m + 1.916 * math.sin(rad(m)) + 0.020 * math.sin(rad(2 * m)) + 282.634) % 360
    ra = deg(math.atan(0.91764 * math.tan(rad(lsun)))) % 360
    ra += (math.floor(lsun / 90) * 90) - (math.floor(ra / 90) * 90)
    ra /= 15.0
    sin_dec = 0.39782 * math.sin(rad(lsun))
    cos_dec = math.cos(math.asin(sin_dec))
    cos_h = (math.cos(rad(ZENITH)) - sin_dec * math.sin(rad(lat))) / (cos_dec * math.cos(rad(lat)))
    if cos_h > 1 or cos_h < -1:
        return None
    h = (360 - deg(math.acos(cos_h))) if rising else deg(math.acos(cos_h))
    h /= 15.0
    tt = h + ra - 0.06571 * t - 6.622
    ut = (tt - lng_hour) % 24
    base = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    return (base + timedelta(hours=ut)).astimezone(TZ_LOCAL)


def sunset(day: date, lat: float, lon: float) -> Optional[datetime]:
    return _event(day, lat, lon, rising=False)


def sunrise(day: date, lat: float, lon: float) -> Optional[datetime]:
    return _event(day, lat, lon, rising=True)


def night_windows_around(moment: datetime, lat: float, lon: float) -> list[Tuple[datetime, datetime]]:
    """Open night intervals (sunset(d), sunrise(d+1)) that may contain `moment` (local date d-1 and d)."""
    local = moment.astimezone(TZ_LOCAL)
    out = []
    for offset in (-1, 0):
        d = local.date() + timedelta(days=offset)
        ss = sunset(d, lat, lon)
        sr = sunrise(d + timedelta(days=1), lat, lon)
        if ss and sr:
            out.append((ss, sr))
    return out
