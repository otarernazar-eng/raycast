#!/usr/bin/env python3
"""SafeTrip — сквозной демо-прогон «одна система» для жюри (≈90 с).

Что видно одновременно на трёх экранах:
  телефон туриста  → «Ваш вызов на пульте 112»: Принят → Экипаж → Дрон ищет → Найден
  пульт 112 (wall) → инцидент, план 44 ячеек, ячейки закрашиваются по мере облёта, находка в ячейке
  3D / VR          → те же ячейки и та же находка (плашка «Связь с пультом 112»)

ЧЕСТНО: это СИМУЛЯЦИЯ полёта. Отметки ячеек ставит скрипт (на реальном вылете — пилот кнопками),
находку пишет скрипт в alerts.json с provider="DEMO-симуляция" (на реальном вылете — esp32_cam_usb).
Контракты API и файлов — те же, что в реальном полёте (см. scripts/e2e_platform.py).

Запуск (сервер уже работает, SAFETRIP_DEMO=1):
    python scripts/demo_story.py                      # http://127.0.0.1:8000, шаг 3 с
    python scripts/demo_story.py --base http://192.168.1.10:8000 --pace 2
Перед прогоном откройте:  телефон /  ·  проектор /?display=wall&role=rescuer
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALERTS = ROOT / "esp32_cam_usb" / "alerts.json"
LAT, LON = 43.4150, 54.0700          # урочище Бозжыра (последняя известная точка)


def call(base: str, method: str, path: str, body=None, token: str | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("X-Shift-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8") or "{}")


def say(step: str, text: str) -> None:
    print(f"\033[1m{step}\033[0m  {text}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--pace", type=float, default=3.0, help="секунд между событиями")
    ap.add_argument("--cells", type=int, default=10, help="сколько ячеек облететь до находки")
    a = ap.parse_args()
    base, pace = a.base.rstrip("/"), max(0.5, a.pace)
    uid = "inc_demo_" + datetime.now().strftime("%H%M%S")

    st, j = call(base, "POST", "/api/sos/send", {
        "lat": LAT, "lon": LON, "people": 2, "vehicle": "Toyota Prado 4WD", "water_l": 3,
        "incident": "Бозжыра: водитель в красной куртке ушёл искать связь, не вернулся",
        "uid": uid})
    if st != 200 or not j.get("sent"):
        print("SOS не отправлен:", st, j); return 1
    sid = j.get("dispatch_id")
    say("1/6 SOS", f"турист отправил вызов · инцидент {uid} · № {sid}")
    time.sleep(pace)

    st, j = call(base, "POST", "/api/auth/login", {"role": "rescuer", "name": "ДЧС-Актау #112", "code": "1120"})
    tok = j.get("token")
    if not tok:
        print("Вход смены не удался (нужен SAFETRIP_DEMO=1 или верный код):", st, j); return 1
    # тот же путь, что кнопки пульта: статус карточки SOS и статус инцидента меняются вместе
    call(base, "PATCH", f"/api/rescue/sos/{sid}", {"status": "assigned", "assigned_rescuer": "ДЧС-Актау #112", "uid": uid}, tok)
    say("2/6 Пульт", "экипаж назначен (assigned)")
    time.sleep(pace)

    st, j = call(base, "POST", "/api/drone/missions", {"description": "человек в красной куртке", "incident_uid": uid,
                                                        "target_lat": LAT, "target_lon": LON}, tok)
    mid = j.get("mission_id") or (j.get("mission") or {}).get("id")
    if not mid:
        print("Миссия не создана:", st, j); return 1
    say("3/6 Дрон", f"миссия {mid} — поиск по описанию «человек в красной куртке» (searching)")
    time.sleep(pace)

    for k in range(1, a.cells + 1):
        cid = f"C{k:02d}"
        call(base, "POST", f"/api/drone/missions/{mid}/cell", {"cell_id": cid, "state": "flying"}, tok)
        time.sleep(pace / 2)
        call(base, "POST", f"/api/drone/missions/{mid}/cell", {"cell_id": cid, "state": "done"}, tok)
        say("4/6 Облёт", f"{cid} осмотрена ({k}/{a.cells}) — «осмотрено» ≠ «найдено»")
        time.sleep(pace / 2)

    find = f"C{a.cells + 1:02d}"
    call(base, "POST", f"/api/drone/missions/{mid}/cell", {"cell_id": find, "state": "flying"}, tok)
    now = datetime.now(timezone.utc)
    alert = [{
        "uid": f"m_demo_{now.strftime('%H%M%S')}", "incident_uid": uid,
        "timestamp": now.isoformat(timespec="seconds"), "detected_at": now.isoformat(timespec="seconds"),
        "description": "человек в красной куртке", "confidence": 88,
        "reason": "ДЕМО: красная куртка совпадает с описанием (кадр не с реального полёта)",
        "provider": "DEMO-симуляция",
        "coordinates": {"lat": LAT, "lon": LON, "location_is_estimate": True},
        "location_is_estimate": True, "loc_kind": "cell", "cell_id": find,
        "cell_marked_at": (now - timedelta(seconds=5)).isoformat(timespec="seconds"),
        "location": {"kind": "cell", "cell_id": find},
    }]
    ALERTS.parent.mkdir(parents=True, exist_ok=True)
    tmp = ALERTS.with_suffix(".tmp"); tmp.write_text(json.dumps(alert, ensure_ascii=False), encoding="utf-8"); tmp.replace(ALERTS)
    say("5/6 Находка", f"кандидат в ячейке {find} — пульт и 3D показывают ту же ячейку; подтверждает спасатель на месте")
    time.sleep(pace)

    call(base, "PATCH", f"/api/rescue/sos/{sid}", {"status": "found", "uid": uid}, tok)
    say("6/6 Найден", "спасатель подтвердил (found) — у туриста на телефоне «Найден». Закрыть: кнопка «Спасён» на пульте.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
