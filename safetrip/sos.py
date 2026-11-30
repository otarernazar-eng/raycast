"""SOS message generator (<= 160 Latin/ASCII chars) and local check-in persistence."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from safetrip.geo import TZ_AKTAU

CYR_TO_LAT: Dict[str, str] = {
    "а": "a", "ә": "a", "б": "b", "в": "v", "г": "g", "ғ": "g", "д": "d",
    "е": "e", "ё": "e", "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k",
    "қ": "q", "л": "l", "м": "m", "н": "n", "ң": "ng", "о": "o", "ө": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ұ": "u", "ү": "u",
    "ф": "f", "х": "h", "һ": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "і": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def to_ascii_latin(text: str) -> str:
    out = []
    for ch in text:
        low = ch.lower()
        if low in CYR_TO_LAT:
            mapped = CYR_TO_LAT[low]
            if ch.isupper() and mapped:
                mapped = mapped[0].upper() + mapped[1:]
            out.append(mapped)
        elif 32 <= ord(ch) <= 126:
            out.append(ch)
        elif ch in ("\n", "\t"):
            out.append(" ")
    cleaned = re.sub(r"\s+", " ", "".join(out)).strip()
    return cleaned


def generate_sos_message(
    lat: Optional[float],
    lon: Optional[float],
    people: int,
    vehicle: str,
    water_l: float,
    incident: str,
    return_deadline: Optional[str] = None,
    lang: str = "ru",
    checkin_file: Optional[Path] = None,
) -> Dict[str, Any]:
    """Generate <=160 char ASCII SOS message and optionally save return_deadline locally."""
    if lat is None or lon is None:
        prompts = {
            "ru": "Укажите координаты (широта, долгота) для формирования SOS-сообщения.",
            "kk": "SOS хабарламасын жасау үшін координаттарды (ендік, бойлық) енгізіңіз.",
            "en": "Please provide coordinates (latitude, longitude) to generate the SOS message.",
        }
        return {
            "ready": False,
            "status": "coordinates_required",
            "message": prompts.get(lang, prompts["ru"]),
            "sos_text": "",
            "length": 0,
        }

    if return_deadline and checkin_file is not None:
        checkin_file.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "return_deadline": return_deadline,
            "saved_at": datetime.now(TZ_AKTAU).isoformat(),
            "lat": lat,
            "lon": lon,
            "people": people,
            "vehicle": vehicle,
        }
        checkin_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    coord_str = f"{lat:.5f},{lon:.5f}"
    veh_ascii = to_ascii_latin(vehicle or "car")[:24]
    inc_ascii = to_ascii_latin(incident or "need help")
    water_str = f"{water_l:.0f}L" if float(water_l).is_integer() else f"{water_l:.1f}L"

    prefix = f"SOS {coord_str} P:{people} V:{veh_ascii} W:{water_str} "
    max_inc_len = max(0, 160 - len(prefix))
    if len(inc_ascii) > max_inc_len:
        inc_ascii = inc_ascii[: max(0, max_inc_len - 3)].rstrip() + ("..." if max_inc_len >= 3 else "")

    sos_text = (prefix + inc_ascii).strip()
    if len(sos_text) > 160:
        sos_text = sos_text[:160].rstrip()

    status_labels = {
        "ru": "Подготовлено к отправке",
        "kk": "Жіберуге дайын",
        "en": "Prepared to send",
    }

    return {
        "ready": True,
        "status": "prepared",
        "status_label": status_labels.get(lang, status_labels["ru"]),
        "sos_text": sos_text,
        "length": len(sos_text),
        "return_deadline": return_deadline,
        "sms_uri": f"sms:112?body={sos_text}",
    }
