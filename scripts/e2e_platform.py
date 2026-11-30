"""End-to-end platform contract verification for SafeTrip Mangystau (T17).

Runs 100% offline against an isolated temporary directory (never writes to repo data/local or esp32_cam_usb).
Also verifies that the frontend reader contract in safetrip_app/web/index.html matches the exact JSON shape
returned by safetrip_app/main.py.

Usage:
    python scripts/e2e_platform.py
    python scripts/e2e_platform.py --break-contract   # self-test: must fail with non-zero exit code
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "safetrip_app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))


def _fail(step: str, msg: str) -> None:
    print(f"[E2E FAIL] {step}: {msg}", file=sys.stderr)
    raise AssertionError(f"{step}: {msg}")


def _check(cond: bool, step: str, msg: str) -> None:
    if not cond:
        _fail(step, msg)


def run_e2e(break_contract: bool = False) -> None:
    os.environ["SAFETRIP_SYNC"] = "0"
    os.environ["SAFETRIP_OFFLINE"] = "1"
    os.environ["SAFETRIP_NO_SEED"] = "1"
    os.environ["SAFETRIP_AUTH"] = "1"
    os.environ["SAFETRIP_SHIFT_CODE"] = "1120"
    os.environ["SAFETRIP_SHIFT_SECRET"] = "e2e-test-shift-secret-32-bytes-minimum-key!"

    import main
    from fastapi.testclient import TestClient
    from safetrip import auth
    from safetrip.incidents import IncidentStore

    with tempfile.TemporaryDirectory(prefix="safetrip_e2e_") as tmp_dir:
        t = Path(tmp_dir)
        local_dir = t / "local"
        esp_dir = t / "esp32"
        local_dir.mkdir(parents=True, exist_ok=True)
        esp_dir.mkdir(parents=True, exist_ok=True)

        inc_store = IncidentStore(local_dir / "incidents.json", cloud=None)
        auth.RATE.reset()

        patches = [
            mock.patch.object(main, "_get_db_url", return_value=""),
            mock.patch.object(main, "_sos_file", return_value=local_dir / "sos_dispatches.jsonl"),
            mock.patch.object(main, "LOCAL_MISSIONS_FILE", local_dir / "drone_missions.json"),
            mock.patch.object(main, "SEED_MARKER_FILE", local_dir / ".seeded_demo_sos"),
            mock.patch.object(main, "ACTIVE_MISSION_FILE", esp_dir / "active_mission.json"),
            mock.patch.object(main, "ACTIVE_CELLS_FILE", esp_dir / "active_cells.json"),
            mock.patch.object(main, "TELEMETRY_FILE", esp_dir / "drone_telemetry.json"),
            mock.patch.object(main, "ESP32_ALERTS_FILE", esp_dir / "alerts.json"),
            mock.patch.object(main, "INCIDENTS", inc_store),
        ]
        for p in patches:
            p.start()

        try:
            client = TestClient(main.app)

            # ------------------------------------------------------------------
            # 1) Login with shift code -> token; /api/rescue/sos without token -> 401, with token -> 200
            # ------------------------------------------------------------------
            r_unauth = client.get("/api/rescue/sos")
            _check(r_unauth.status_code == 401, "Step 1 (auth guard)", f"Expected 401 without token, got {r_unauth.status_code}")

            r_bad_login = client.post("/api/auth/login", json={"role": "rescuer", "name": "Спасатель", "code": "0000"})
            _check(r_bad_login.json().get("ok") is False, "Step 1 (bad shift code)", f"Expected ok=False on bad code, got {r_bad_login.json()}")

            r_login = client.post("/api/auth/login", json={"role": "rescuer", "name": "Экипаж 112", "code": "1120"})
            _check(r_login.status_code == 200 and r_login.json().get("ok") is True, "Step 1 (login)", f"Login failed: {r_login.text}")
            token = r_login.json().get("token")
            _check(bool(token) and "." in str(token), "Step 1 (token format)", f"Invalid token returned: {token!r}")
            headers = {auth.TOKEN_HEADER: token}

            r_sos_list = client.get("/api/rescue/sos", headers=headers)
            _check(r_sos_list.status_code == 200 and r_sos_list.json().get("ok") is True, "Step 1 (authed /api/rescue/sos)", f"Expected 200, got {r_sos_list.status_code}")
            print("[OK] Step 1: Login with shift code -> token; /api/rescue/sos 401 without token, 200 with token")

            # ------------------------------------------------------------------
            # 2) POST /api/sos/send with uid -> record created; same uid again -> no duplicate (duplicate=true)
            # ------------------------------------------------------------------
            uid = "inc_e2e_bozzhyra_01"
            sos_payload = {
                "lat": 43.4150,
                "lon": 54.0700,
                "people": 2,
                "vehicle": "Toyota Prado 4WD",
                "water_l": 4.5,
                "incident": "Застряли у Бозжыры, водитель в красной куртке ушёл искать связь",
                "return_deadline": "2026-12-01T18:00:00",
                "uid": uid,
            }
            r_sos1 = client.post("/api/sos/send", json=sos_payload)
            j_sos1 = r_sos1.json()
            _check(r_sos1.status_code == 200 and j_sos1.get("sent") is True, "Step 2 (first SOS send)", f"Unexpected response: {j_sos1}")
            _check(j_sos1.get("uid") == uid and j_sos1.get("incident_uid") == uid, "Step 2 (SOS uid)", f"UID mismatch: {j_sos1}")
            _check(not j_sos1.get("duplicate"), "Step 2 (first SOS not duplicate)", f"First send flagged duplicate: {j_sos1}")
            sos_id = j_sos1["dispatch_id"]

            r_sos2 = client.post("/api/sos/send", json=sos_payload)
            j_sos2 = r_sos2.json()
            _check(r_sos2.status_code == 200 and j_sos2.get("duplicate") is True, "Step 2 (duplicate SOS send)", f"Expected duplicate=True, got {j_sos2}")
            _check(j_sos2.get("dispatch_id") == sos_id, "Step 2 (idempotent dispatch_id)", f"dispatch_id changed: {j_sos2.get('dispatch_id')} != {sos_id}")

            alerts_now = client.get("/api/rescue/sos", headers=headers).json().get("alerts", [])
            matching_alerts = [a for a in alerts_now if a.get("uid") == uid]
            _check(len(matching_alerts) == 1, "Step 2 (no duplicate row in /api/rescue/sos)", f"Expected 1 row for {uid}, found {len(matching_alerts)}")
            print(f"[OK] Step 2: POST /api/sos/send idempotent by uid={uid} (dispatch_id={sos_id}, duplicate=True on retry)")

            # ------------------------------------------------------------------
            # 3) GET /api/incidents/{uid}; PATCH forward (new->assigned->searching->found->closed) passes, backward rejected
            # ------------------------------------------------------------------
            uid_lifecycle = "inc_e2e_lifecycle_01"
            r_inc_create = client.post("/api/incidents", json={"uid": uid_lifecycle, "kind": "sos", "lat": 43.415, "lon": 54.07, "note": "e2e lifecycle"})
            _check(r_inc_create.status_code == 200 and r_inc_create.json()["incident"]["status"] == "new", "Step 3 (incident create)", f"Failed: {r_inc_create.text}")

            r_inc_get = client.get(f"/api/incidents/{uid_lifecycle}")
            _check(r_inc_get.status_code == 200 and r_inc_get.json()["incident"]["status"] == "new", "Step 3 (GET incident)", f"Failed: {r_inc_get.text}")
            _check("note" not in r_inc_get.json()["incident"] and "lat" not in r_inc_get.json()["incident"], "Step 3 (public_view privacy)", "Open GET leaked private fields")

            prev_rev = r_inc_get.json()["incident"]["rev"]
            for next_st in ("assigned", "searching", "found", "closed"):
                r_p = client.patch(f"/api/incidents/{uid_lifecycle}", json={"status": next_st}, headers=headers)
                jp = r_p.json()
                _check(r_p.status_code == 200 and jp.get("ok") is True and jp.get("applied") is True, f"Step 3 (forward -> {next_st})", f"Forward patch failed: {jp}")
                _check(jp["incident"]["status"] == next_st and jp["incident"]["rev"] > prev_rev, f"Step 3 (status/rev -> {next_st})", f"Bad state: {jp}")
                prev_rev = jp["incident"]["rev"]

                # Try backward transition to 'new' -> must NOT regress status (applied=False, status stays next_st)
                r_back = client.patch(f"/api/incidents/{uid_lifecycle}", json={"status": "new"}, headers=headers)
                jb = r_back.json()
                _check(r_back.status_code == 200 and jb.get("applied") is False, f"Step 3 (backward from {next_st} -> new)", f"Backward transition was applied! {jb}")
                _check(jb["incident"]["status"] == next_st and jb["incident"]["rev"] == prev_rev, f"Step 3 (no regression from {next_st})", f"Status regressed: {jb}")
            print("[OK] Step 3: GET /api/incidents/{uid} & monotonic PATCH new->assigned->searching->found->closed (backward rejected)")

            # ------------------------------------------------------------------
            # 4) GET /api/incidents/{uid}/cells?radius_m=150&profile=esp32cam -> 44 cells, 5 batteries
            # ------------------------------------------------------------------
            r_cells = client.get(f"/api/incidents/{uid}/cells?radius_m=150&profile=esp32cam", headers=headers)
            _check(r_cells.status_code == 200, "Step 4 (GET cells HTTP 200)", f"Got {r_cells.status_code}: {r_cells.text}")
            j_cells = r_cells.json()
            expected_cells = 999 if break_contract else 44
            _check(len(j_cells.get("cells", [])) == expected_cells, "Step 4 (44 cells)", f"Expected {expected_cells} cells, got {len(j_cells.get('cells', []))}")
            _check(j_cells.get("batteries") == 5 and len(j_cells.get("batteries_detail", [])) == 5, "Step 4 (5 batteries)", f"Expected 5 batteries, got {j_cells.get('batteries')}")
            print("[OK] Step 4: GET /api/incidents/{uid}/cells?radius_m=150&profile=esp32cam -> 44 cells, 5 batteries")

            # ------------------------------------------------------------------
            # 5) POST /api/drone/missions -> mission_id; mark C01 flying then done -> 200; old/foreign mission_id -> 409
            # ------------------------------------------------------------------
            r_m1 = client.post(
                "/api/drone/missions",
                json={"description": "первая миссия", "sos_id": sos_id, "incident_uid": uid, "target_lat": 43.415, "target_lon": 54.07},
                headers=headers,
            )
            _check(r_m1.status_code == 200 and r_m1.json().get("ok") is True, "Step 5 (create mission 1)", f"Failed: {r_m1.text}")
            m1_id = r_m1.json()["mission"]["id"]

            r_m2 = client.post(
                "/api/drone/missions",
                json={"description": "человек в красной куртке", "sos_id": sos_id, "incident_uid": uid, "target_lat": 43.415, "target_lon": 54.07},
                headers=headers,
            )
            _check(r_m2.status_code == 200 and r_m2.json().get("ok") is True, "Step 5 (create mission 2)", f"Failed: {r_m2.text}")
            m2_id = r_m2.json()["mission"]["id"]
            _check(m2_id != m1_id, "Step 5 (distinct mission_id)", f"m1_id == m2_id == {m1_id}")

            r_fly = client.post(f"/api/drone/missions/{m2_id}/cell", json={"cell_id": "C01", "state": "flying"}, headers=headers)
            _check(r_fly.status_code == 200 and r_fly.json()["cells"].get("C01") == "flying", "Step 5 (cell flying -> 200)", f"Failed: {r_fly.text}")

            r_done = client.post(f"/api/drone/missions/{m2_id}/cell", json={"cell_id": "C01", "state": "done"}, headers=headers)
            _check(r_done.status_code == 200 and r_done.json()["cells"].get("C01") == "done", "Step 5 (cell done -> 200)", f"Failed: {r_done.text}")

            # Old mission m1_id -> must return 409
            r_old_cell = client.post(f"/api/drone/missions/{m1_id}/cell", json={"cell_id": "C02", "state": "flying"}, headers=headers)
            _check(r_old_cell.status_code == 409, "Step 5 (old mission cell -> 409)", f"Expected 409 for old mission {m1_id}, got {r_old_cell.status_code}")

            r_old_stop = client.post(f"/api/drone/missions/{m1_id}/stop", headers=headers)
            _check(r_old_stop.status_code == 409, "Step 5 (old mission stop -> 409)", f"Expected 409 for stopping old mission {m1_id}, got {r_old_stop.status_code}")

            # Foreign incident_uid on active mission -> 409
            r_foreign_uid = client.post(
                f"/api/drone/missions/{m2_id}/cell",
                json={"cell_id": "C02", "state": "flying", "incident_uid": "inc_foreign_999"},
                headers=headers,
            )
            _check(r_foreign_uid.status_code == 409, "Step 5 (foreign incident_uid -> 409)", f"Expected 409 for foreign incident_uid, got {r_foreign_uid.status_code}")
            print(f"[OK] Step 5: Mission dispatch (m1={m1_id} superseded by m2={m2_id}); C01 flying->done (200); stale/foreign requests -> 409")

            # ------------------------------------------------------------------
            # 6) Write test finding to alerts.json (cell_id="C01", loc_kind="cell", UTC +00:00)
            #    and verify GET /api/drone/state returns cell_id, loc_kind, location_is_estimate and cells["C01"]=="done"
            # ------------------------------------------------------------------
            now_utc = datetime.now(timezone.utc)
            marked_utc = (now_utc - timedelta(seconds=25)).isoformat(timespec="seconds")
            detected_utc = (now_utc + timedelta(seconds=2)).isoformat(timespec="seconds")
            test_alert = [
                {
                    "uid": "m_20261201000000_e2e1",
                    "incident_uid": uid,
                    "timestamp": detected_utc,
                    "detected_at": detected_utc,
                    "description": "человек в красной куртке",
                    "confidence": 93,
                    "reason": "Красная куртка и тёмные брюки совпадают с описанием",
                    "provider": "Gemini (gemini-3.5-flash-lite)",
                    "coordinates": {
                        "lat": 43.41518,
                        "lon": 54.07025,
                        "maps_url": "https://maps.google.com/?q=43.415180,54.070250",
                        "location_is_estimate": True,
                    },
                    "location_is_estimate": True,
                    "loc_kind": "cell",
                    "cell_id": "C01",
                    "cell_marked_at": marked_utc,
                    "location": {"kind": "cell", "cell_id": "C01", "marked_at": marked_utc},
                }
            ]
            (esp_dir / "alerts.json").write_text(json.dumps(test_alert, ensure_ascii=False), encoding="utf-8")

            r_state = client.get("/api/drone/state", headers=headers)
            _check(r_state.status_code == 200 and r_state.json().get("ok") is True, "Step 6 (GET /api/drone/state)", f"Failed: {r_state.text}")
            st = r_state.json()
            _check(st.get("cells") == {"C01": "done"}, "Step 6 (state.cells['C01'] == 'done')", f"Got cells={st.get('cells')}")
            _check(len(st.get("matches", [])) == 1, "Step 6 (1 match in state)", f"Got matches={st.get('matches')}")
            mt0 = st["matches"][0]
            _check(mt0.get("cell_id") == "C01", "Step 6 (match.cell_id == 'C01')", f"Got {mt0}")
            _check(mt0.get("loc_kind") == "cell", "Step 6 (match.loc_kind == 'cell')", f"Got {mt0}")
            _check(mt0.get("location_is_estimate") is True, "Step 6 (match.location_is_estimate is True)", f"Got {mt0}")
            _check(st["active_mission"].get("match_found") is True, "Step 6 (timezone-aware match_found is True)", f"Got {st['active_mission']}")
            print("[OK] Step 6: alerts.json UTC finding -> GET /api/drone/state returns cell_id='C01', loc_kind='cell', location_is_estimate=True, cells={'C01': 'done'}")

            # ------------------------------------------------------------------
            # 7) Verify frontend contract in safetrip_app/web/index.html against backend payloads
            # ------------------------------------------------------------------
            html = (APP_DIR / "web" / "index.html").read_text(encoding="utf-8")

            # 7a. DRONE_STATE.cells: backend returns dict {"C01": "done"}; index.html serverCellStates() handles dict
            _check("DRONE_STATE && DRONE_STATE.cells" in html and "Object.entries(c)" in html, "Step 7 (DRONE_STATE.cells reader)", "index.html does not read DRONE_STATE.cells as dict")

            # 7b. Batteries minutes in renderPlanPanel: backend returns d.batteries as int (5) and d.batteries_detail as list of dicts with time_s!
            # Check that index.html reads d.batteries_detail[bi] and time_s so per-battery flight minutes are displayed.
            _check("batteries_detail" in html and "time_s" in html, "Step 7 (batteries_detail & time_s in index.html)", "index.html does not read d.batteries_detail[bi].time_s from /api/incidents/{uid}/cells!")

            # 7c. marked_age_s / cell_marked_at in findLabel:
            # Backend /api/drone/state returns cells_current.marked_at (or item.cell_marked_at if present);
            # check that index.html computes age when marked_age_s is not pre-populated by backend.
            _check(
                "cell_marked_at" in html or "cells_current" in html,
                "Step 7 (findLabel cell age calculation in index.html)",
                "index.html only checks m.marked_age_s (which backend never sends) without falling back to cell_marked_at / cells_current.marked_at!",
            )
            print("[OK] Step 7: Frontend reader contract in safetrip_app/web/index.html matches backend JSON shape")

        finally:
            for p in reversed(patches):
                p.stop()


def main() -> int:
    ap = argparse.ArgumentParser(description="SafeTrip Mangystau E2E platform contract test")
    ap.add_argument("--break-contract", action="store_true", help="Intentionally break contract expectation to verify red failure")
    args = ap.parse_args()
    try:
        run_e2e(break_contract=args.break_contract)
    except AssertionError:
        return 1
    print("E2E PLATFORM CONTRACT: ALL 7 STEPS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
