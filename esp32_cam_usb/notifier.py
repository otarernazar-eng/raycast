from __future__ import annotations

import json
import os
import threading
import winsound
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, Tuple

import requests

from db import save_match_to_neon

BASE_DIR = Path(__file__).parent
ALERTS_FILE = BASE_DIR / "alerts.json"


def detect_approx_gps() -> Tuple[float, float, str]:
    """Try to get approximate lat/lon from IP geolocation; fallback to Almaty."""
    try:
        r = requests.get("http://ip-api.com/json/?fields=status,lat,lon,city", timeout=3)
        if r.status_code == 200:
            data = r.json()
            if data.get("status") == "success":
                return float(data["lat"]), float(data["lon"]), str(data.get("city", "IP-GPS"))
    except Exception:
        pass
    return 43.238949, 76.889709, "Default"


def play_alert_sound() -> None:
    def _beep() -> None:
        try:
            for freq in (880, 1175, 1568):
                winsound.Beep(freq, 140)
        except Exception:
            pass

    threading.Thread(target=_beep, daemon=True).start()


def send_match_alert(
    *,
    description: str,
    confidence: int,
    reason: str,
    provider: str,
    lat: float,
    lon: float,
    bbox: Tuple[int, int, int, int],
    photo_path: Path,
    telegram_token: Optional[str] = None,
    telegram_chat_id: Optional[str] = None,
    webhook_url: Optional[str] = None,
) -> dict[str, Any]:
    ts = datetime.now().isoformat(timespec="seconds")
    maps_url = f"https://maps.google.com/?q={lat:.6f},{lon:.6f}"
    x1, y1, x2, y2 = bbox
    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2

    record: dict[str, Any] = {
        "timestamp": ts,
        "description": description,
        "confidence": confidence,
        "reason": reason,
        "provider": provider,
        "coordinates": {
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "maps_url": maps_url,
        },
        "frame_bbox": {"x1": x1, "y1": y1, "x2": x2, "y2": y2, "center": [cx, cy]},
        "photo_path": str(photo_path),
        "delivery": [],
    }

    # 1. Local alert log (alerts.json)
    alerts = []
    if ALERTS_FILE.exists():
        try:
            alerts = json.loads(ALERTS_FILE.read_text(encoding="utf-8"))
        except Exception:
            alerts = []
    alerts.append(record)
    ALERTS_FILE.write_text(json.dumps(alerts, ensure_ascii=False, indent=2), encoding="utf-8")
    record["delivery"].append("alerts.json")

    play_alert_sound()

    # 1.5. Neon Postgres persistence (timestamp, photo, geolocation, AI verdict)
    try:
        row_id = save_match_to_neon(
            detected_at=ts,
            description=description,
            confidence=confidence,
            reason=reason,
            provider=provider,
            lat=lat,
            lon=lon,
            maps_url=maps_url,
            bbox=bbox,
            photo_path=photo_path,
        )
        record["neon_id"] = row_id
        record["delivery"].append(f"neon_db:ok(id={row_id})")
    except Exception as exc:
        record["delivery"].append(f"neon_db:err({exc})")

    # 2. Optional Telegram delivery (photo + GPS coordinates + Google Maps link)
    tg_token = (telegram_token or os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    tg_chat = (telegram_chat_id or os.getenv("TELEGRAM_CHAT_ID") or "").strip()
    if tg_token and tg_chat:
        caption = (
            f"🚨 ЧЕЛОВЕК НАЙДЕН ({confidence}%)\n"
            f"Запрос: {description}\n"
            f"ИИ ({provider}): {reason}\n"
            f"📍 Координаты: {lat:.6f}, {lon:.6f}\n"
            f"🗺 Карта: {maps_url}\n"
            f"🕒 Время: {ts}"
        )
        try:
            with photo_path.open("rb") as f:
                resp = requests.post(
                    f"https://api.telegram.org/bot{tg_token}/sendPhoto",
                    data={"chat_id": tg_chat, "caption": caption},
                    files={"photo": f},
                    timeout=15,
                )
            if resp.status_code == 200:
                record["delivery"].append("telegram:ok")
            else:
                record["delivery"].append(f"telegram:err({resp.status_code})")
        except Exception as exc:
            record["delivery"].append(f"telegram:err({exc})")

    # 3. Optional Webhook delivery
    wh_url = (webhook_url or os.getenv("WEBHOOK_URL") or "").strip()
    if wh_url:
        try:
            resp = requests.post(wh_url, json=record, timeout=10)
            record["delivery"].append(f"webhook:{resp.status_code}")
        except Exception as exc:
            record["delivery"].append(f"webhook:err({exc})")

    return record
