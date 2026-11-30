"""SOS message (<=160 ASCII chars) and local persistence of the check-in deadline."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from safetrip.kb import CYR, DATA_DIR

CHECKIN_FILE = DATA_DIR / "local" / "checkin.json"


def to_ascii(text: str) -> str:
    out = []
    for ch in text:
        low = ch.lower()
        if low in CYR:
            m = CYR[low]
            out.append(m[:1].upper() + m[1:] if ch.isupper() and m else m)
        elif 32 <= ord(ch) <= 126:
            out.append(ch)
        else:
            out.append(" ")
    return re.sub(r"\s+", " ", "".join(out)).strip()


def make_sos(
    lat: Optional[float],
    lon: Optional[float],
    people: int,
    vehicle: str,
    water_l: float,
    incident: str,
    return_deadline: Optional[str] = None,
) -> Dict[str, Any]:
    if lat is None or lon is None:
        return {
            "status": "coordinates_required",
            "ready": False,
            "message_ru": "Укажите координаты (широта, долгота) для формирования SOS.",
            "message_kk": "SOS жасау үшін координаттарды (ендік, бойлық) енгізіңіз.",
            "message_en": "Please enter coordinates (latitude, longitude) to build the SOS.",
        }
    if return_deadline:
        save_checkin(return_deadline)
    ret = ""
    if return_deadline:
        try:
            ret = " RET " + datetime.fromisoformat(return_deadline).strftime("%d.%m %H:%M")
        except ValueError:
            ret = ""
    head = f"SOS {lat:.5f},{lon:.5f} P{int(people)} {to_ascii(vehicle)[:14]} W{water_l:.0f}L{ret} "
    text = (head + to_ascii(incident))[:160].rstrip()
    return {
        "status": "prepared",
        "ready": True,
        "status_text": "Подготовлено к отправке",
        "text": text,
        "length": len(text),
        "return_deadline": return_deadline,
    }


def save_checkin(deadline: str) -> None:
    CHECKIN_FILE.parent.mkdir(parents=True, exist_ok=True)
    CHECKIN_FILE.write_text(
        json.dumps({"return_deadline": deadline, "saved_at": datetime.now().isoformat(timespec="seconds")}),
        encoding="utf-8",
    )


def load_checkin() -> Optional[Dict[str, Any]]:
    if CHECKIN_FILE.exists():
        try:
            return json.loads(CHECKIN_FILE.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None
