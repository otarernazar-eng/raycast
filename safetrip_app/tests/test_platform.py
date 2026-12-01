"""Platform tests: shift token, middleware, incident hub, SOS merge, search cells, active_cells.json.

No network, no Neon: "cloud" is a fake object. All files go to a temp dir (main's path constants are patched).
Run: python -m unittest tests.test_platform   (or discover -s tests)
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from safetrip import auth, cells as cellslib  # noqa: E402
from safetrip.incidents import IncidentStore, merge_records, new_uid  # noqa: E402

try:
    from fastapi.testclient import TestClient
except Exception:  # httpx missing
    TestClient = None  # type: ignore[assignment]

TEST_SECRET = b"unit-test-secret-0123456789abcdef0123456789"


class FakeCloud:
    """Stands in for Neon: in-memory table keyed by uid; `down=True` makes every call raise."""

    def __init__(self) -> None:
        self.rows = {}
        self.down = False
        self.pushes = []

    def _chk(self) -> None:
        if self.down:
            raise ConnectionError("cloud down")

    def fetch_all(self):
        self._chk()
        return [dict(r) for r in self.rows.values()]

    def get(self, uid):
        self._chk()
        r = self.rows.get(uid)
        return dict(r) if r else None

    def push(self, rec):
        self._chk()
        self.pushes.append((rec["uid"], rec["rev"]))
        cur = self.rows.get(rec["uid"])
        if cur is None or int(cur["rev"]) < int(rec["rev"]):
            self.rows[rec["uid"]] = dict(rec)
        return True


class PlatformCase(unittest.TestCase):
    """Isolated main.py: temp data dir, offline, auth on, fixed secret."""

    ENV = {"SAFETRIP_OFFLINE": "1", "SAFETRIP_NO_SEED": "1", "SAFETRIP_AUTH": "1",
           "SAFETRIP_SHIFT_SECRET": TEST_SECRET.decode(), "SAFETRIP_SYNC": "0"}

    def setUp(self) -> None:
        import main

        self.main = main
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.t = t
        (t / "local").mkdir()
        (t / "esp32").mkdir()
        self.cloud = FakeCloud()
        patches = [
            mock.patch.dict(os.environ, self.ENV),
            mock.patch.object(main, "DATA_DIR", t),
            mock.patch.object(main, "LOCAL_MISSIONS_FILE", t / "local" / "drone_missions.json"),
            mock.patch.object(main, "SEED_MARKER_FILE", t / "local" / ".seeded"),
            mock.patch.object(main, "ACTIVE_MISSION_FILE", t / "esp32" / "active_mission.json"),
            mock.patch.object(main, "ACTIVE_CELLS_FILE", t / "esp32" / "active_cells.json"),
            mock.patch.object(main, "ESP32_ALERTS_FILE", t / "esp32" / "alerts.json"),
            mock.patch.object(main, "TELEMETRY_FILE", t / "esp32" / "drone_telemetry.json"),
            mock.patch.object(main, "INCIDENTS", IncidentStore(t / "local" / "incidents.json", cloud=self.cloud)),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)
        auth.RATE.reset()
        self.client = TestClient(main.app) if TestClient else None

    # helpers
    def token(self) -> dict:
        tok, _ = auth.issue_token("Тест")
        return {auth.TOKEN_HEADER: tok}

    def sos_body(self, **kw):
        body = {"lat": 43.415, "lon": 54.07, "people": 2, "vehicle": "Prado 4WD", "water_l": 5, "incident": "тест"}
        body.update(kw)
        return body


# =============================================================================== token
class TestToken(unittest.TestCase):
    def test_issue_verify_roundtrip_and_format(self):
        tok, exp = auth.issue_token("Асхат", now=1000, secret=TEST_SECRET)
        self.assertEqual(exp, 1000 + 12 * 3600)
        p64, sig = tok.split(".")
        self.assertRegex(p64, r"^[A-Za-z0-9_-]+$")
        self.assertRegex(sig, r"^[0-9a-f]{64}$")
        payload = auth.verify_token(tok, now=1001, secret=TEST_SECRET)
        self.assertEqual(payload, {"role": "rescuer", "exp": exp, "name": "Асхат"})

    def test_expiry(self):
        tok, exp = auth.issue_token("x", now=1000, secret=TEST_SECRET)
        self.assertIsNotNone(auth.verify_token(tok, now=exp, secret=TEST_SECRET))
        self.assertIsNone(auth.verify_token(tok, now=exp + 1, secret=TEST_SECRET))

    def test_tampering_is_rejected(self):
        import base64

        tok, _ = auth.issue_token("x", now=1000, secret=TEST_SECRET)
        p64, sig = tok.split(".")
        forged = json.dumps({"role": "rescuer", "exp": 9999999999, "name": "x"}).encode()
        p64_bad = base64.urlsafe_b64encode(forged).decode().rstrip("=")
        self.assertIsNone(auth.verify_token(p64_bad + "." + sig, now=1001, secret=TEST_SECRET))      # payload swapped
        self.assertIsNone(auth.verify_token(p64 + "." + "0" * 64, now=1001, secret=TEST_SECRET))     # signature swapped
        self.assertIsNone(auth.verify_token(tok, now=1001, secret=b"another-secret"))                 # other secret
        for junk in ("", "abc", "a.b.c", ".", None, "x" * 5000):
            self.assertIsNone(auth.verify_token(junk, now=1001, secret=TEST_SECRET))

    def test_other_role_is_rejected(self):
        import base64
        import hashlib
        import hmac

        p64 = base64.urlsafe_b64encode(json.dumps({"role": "tourist", "exp": 9999999999}).encode()).decode().rstrip("=")
        sig = hmac.new(TEST_SECRET, p64.encode(), hashlib.sha256).hexdigest()
        self.assertIsNone(auth.verify_token(p64 + "." + sig, now=1, secret=TEST_SECRET))

    def test_secret_persists_across_restart(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"SAFETRIP_SHIFT_SECRET": ""}):
            with mock.patch.object(auth, "SECRET_FILE", Path(d) / "x" / ".shift_secret"):
                auth._SECRET_CACHE = None
                s1 = auth.get_secret()
                tok, _ = auth.issue_token("a")
                auth._SECRET_CACHE = None          # "restart"
                self.assertEqual(auth.get_secret(), s1)
                self.assertIsNotNone(auth.verify_token(tok))
                self.assertGreaterEqual(len(s1), 32)
        auth._SECRET_CACHE = None

    def test_shift_code_and_demo_flag(self):
        with mock.patch.dict(os.environ, {"SAFETRIP_SHIFT_CODE": ""}):
            self.assertTrue(auth.is_demo())
            self.assertTrue(auth.check_code("1120"))
            self.assertFalse(auth.check_code("9999"))
        with mock.patch.dict(os.environ, {"SAFETRIP_SHIFT_CODE": "s3cret"}):
            self.assertFalse(auth.is_demo())
            self.assertTrue(auth.check_code("s3cret"))
            self.assertFalse(auth.check_code("1120"))      # demo codes are dead outside demo mode
            self.assertFalse(auth.check_code("admin"))

    def test_protected_paths(self):
        P = auth.is_protected
        self.assertTrue(P("GET", "/api/rescue/sos"))
        self.assertTrue(P("PATCH", "/api/rescue/sos/3"))
        self.assertTrue(P("POST", "/api/drone/missions"))
        self.assertTrue(P("GET", "/api/drone/state"))
        self.assertTrue(P("GET", "/api/incidents"))
        self.assertFalse(P("POST", "/api/incidents"))
        self.assertFalse(P("GET", "/api/incidents/inc_abc_1234"))
        self.assertTrue(P("PATCH", "/api/incidents/inc_abc_1234"))
        self.assertTrue(P("GET", "/api/incidents/inc_abc_1234/cells"))
        for open_path in ("/api/sos/send", "/api/meta", "/api/assess", "/", "/static/x.js", "/3d/"):
            self.assertFalse(P("POST", open_path))
            self.assertFalse(P("GET", open_path))

    def test_rate_limiter(self):
        r = auth.RateLimiter()
        self.assertTrue(all(r.hit("k", 3, 60, now=i) for i in range(3)))
        self.assertFalse(r.hit("k", 3, 60, now=3))
        self.assertTrue(r.hit("k", 3, 60, now=61))        # window slid
        self.assertTrue(r.hit("other", 3, 60, now=3))


# =============================================================================== middleware / API
@unittest.skipIf(TestClient is None, "httpx not installed")
class TestMiddleware(PlatformCase):
    def test_401_without_token_200_with_token(self):
        c = self.client
        for method, path in (("GET", "/api/rescue/sos"), ("GET", "/api/drone/state"), ("GET", "/api/incidents"),
                             ("POST", "/api/drone/missions"), ("PATCH", "/api/incidents/inc_aaaa_bbbb"),
                             ("GET", "/api/incidents/inc_aaaa_bbbb/cells"), ("PATCH", "/api/rescue/sos/1")):
            r = c.request(method, path, json={})
            self.assertEqual(r.status_code, 401, (method, path))
            self.assertEqual(r.json(), {"ok": False, "error": "auth_required"})
        self.assertEqual(c.get("/api/rescue/sos", headers={auth.TOKEN_HEADER: "garbage"}).status_code, 401)
        h = self.token()
        self.assertEqual(c.get("/api/rescue/sos", headers=h).status_code, 200)
        self.assertEqual(c.get("/api/drone/state", headers=h).status_code, 200)
        self.assertEqual(c.get("/api/incidents", headers=h).status_code, 200)

    def test_open_paths_need_no_token(self):
        c = self.client
        self.assertEqual(c.get("/api/meta").status_code, 200)
        r = c.post("/api/sos/send", json=self.sos_body())
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["sent"])
        r = c.post("/api/incidents", json={"kind": "lost", "lat": 43.4, "lon": 54.0})
        self.assertEqual(r.status_code, 200)
        uid = r.json()["uid"]
        self.assertEqual(c.get(f"/api/incidents/{uid}").status_code, 200)

    def test_expired_token_is_401(self):
        tok, _ = auth.issue_token("x", now=1)     # issued in 1970 -> long expired
        self.assertEqual(self.client.get("/api/rescue/sos", headers={auth.TOKEN_HEADER: tok}).status_code, 401)

    def test_auth_switch_off_opens_everything(self):
        with mock.patch.dict(os.environ, {"SAFETRIP_AUTH": "0"}):
            self.assertEqual(self.client.get("/api/rescue/sos").status_code, 200)
            self.assertEqual(self.client.get("/api/incidents").status_code, 200)

    def test_login_returns_token_that_works(self):
        c = self.client
        r = c.post("/api/auth/login", json={"role": "rescuer", "name": "Ержан", "code": "1120"}).json()
        self.assertTrue(r["ok"])
        self.assertEqual(set(r) >= {"ok", "role", "name", "token", "exp"}, True)
        self.assertEqual(c.get("/api/rescue/sos", headers={auth.TOKEN_HEADER: r["token"]}).status_code, 200)
        bad = c.post("/api/auth/login", json={"role": "rescuer", "code": "0000"}).json()
        self.assertEqual(bad, {"ok": False, "error": "invalid_code"})
        tourist = c.post("/api/auth/login", json={"role": "tourist"}).json()
        self.assertTrue(tourist["ok"])
        self.assertNotIn("token", tourist)

    def test_login_brute_force_limited(self):
        for _ in range(auth.LOGIN_FAILS_PER_MIN):
            self.client.post("/api/auth/login", json={"role": "rescuer", "code": "bad"})
        r = self.client.post("/api/auth/login", json={"role": "rescuer", "code": "1120"}).json()
        self.assertEqual(r["error"], "too_many_attempts")

    def test_meta_demo_flag(self):
        with mock.patch.dict(os.environ, {"SAFETRIP_SHIFT_CODE": ""}):
            self.assertIs(self.client.get("/api/meta").json()["demo"], True)
        with mock.patch.dict(os.environ, {"SAFETRIP_SHIFT_CODE": "real-code"}):
            self.assertIs(self.client.get("/api/meta").json()["demo"], False)

    def test_sos_send_rate_limit_and_field_limits(self):
        for _ in range(auth.SOS_PER_MIN):
            self.assertEqual(self.client.post("/api/sos/send", json=self.sos_body()).status_code, 200)
        r = self.client.post("/api/sos/send", json=self.sos_body())
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.json()["error"], "rate_limited")
        auth.RATE.reset()
        self.assertEqual(self.client.post("/api/sos/send", json=self.sos_body(incident="x" * 501)).status_code, 422)
        self.assertEqual(self.client.post("/api/sos/send", json=self.sos_body(vehicle="v" * 81)).status_code, 422)
        self.assertEqual(self.client.post("/api/sos/send", json=self.sos_body(lat=123)).status_code, 422)

    def test_locate_never_invents_a_position(self):
        r = self.client.get("/api/locate").json()
        self.assertFalse(r["ok"])
        self.assertEqual(r["error"], "no_browser_geo")
        self.assertIn("вручную", r["hint"])
        self.assertNotIn("lat", r)                  # offline: no Aktau fallback any more
        self.assertFalse(r["approximate"])

    def test_locate_approximation_is_flagged(self):
        class R:
            status_code = 200

            def json(self):
                return {"status": "success", "lat": 43.65, "lon": 51.2, "city": "Aktau"}

        with mock.patch.dict(os.environ, {"SAFETRIP_OFFLINE": "0"}), mock.patch.object(self.main.requests, "get", return_value=R()):
            r = self.client.get("/api/locate").json()
        self.assertFalse(r["ok"])
        self.assertTrue(r["approximate"])
        self.assertEqual(r["error"], "no_browser_geo")
        self.assertEqual(r["lat"], 43.65)


# =============================================================================== incidents
class TestIncidentStore(PlatformCase):
    def store(self, cloud="default"):
        return IncidentStore(self.t / "local" / "i2.json", cloud=self.cloud if cloud == "default" else cloud)

    def test_uid_format(self):
        for _ in range(50):
            self.assertRegex(new_uid(), r"^inc_[0-9a-z]+_[0-9a-z]{4}$")

    def test_create_is_idempotent_and_rev_stable(self):
        s = self.store()
        a, created = s.create("inc_test_0001", "lost", lat=43.4, lon=54.0, people=2)
        b, created2 = s.create("inc_test_0001", "lost", lat=43.4, lon=54.0, people=2)
        self.assertTrue(created)
        self.assertFalse(created2)
        self.assertEqual(a["rev"], 1)
        self.assertEqual(b["rev"], 1)                       # identical data: rev does not grow
        self.assertEqual(len(s.list()), 1)
        c, _ = s.create("inc_test_0001", "lost", note="новое поле")
        self.assertEqual(c["rev"], 2)                       # a real change does
        d, _ = s.create("inc_test_0001", "lost", lat=1.0)   # existing value is never overwritten
        self.assertEqual(d["lat"], 43.4)
        self.assertEqual(d["rev"], 2)

    def test_server_generates_uid(self):
        rec, created = self.store().create(None, "sos", lat=1, lon=2)
        self.assertTrue(created)
        self.assertRegex(rec["uid"], r"^inc_[0-9a-z]+_[0-9a-z]{4}$")

    def test_bad_input(self):
        s = self.store()
        with self.assertRaises(ValueError):
            s.create("inc_ok_0001", "bogus")
        with self.assertRaises(ValueError):
            s.create("bad uid!", "sos")
        with self.assertRaises(ValueError):
            s.update("inc_ok_0001", status="nonsense")

    def test_status_is_monotonic(self):
        s = self.store()
        s.create("inc_mono_0001", "sos")
        order = ["assigned", "searching", "found", "closed"]
        rev = 1
        for st in order:
            rec, changed = s.set_status("inc_mono_0001", st)
            self.assertTrue(changed)
            self.assertEqual(rec["status"], st)
            self.assertEqual(rec["rev"], rev + 1)
            rev += 1
        for back in ("new", "assigned", "searching", "found", "closed"):
            rec, changed = s.set_status("inc_mono_0001", back)
            self.assertFalse(changed)
            self.assertEqual(rec["status"], "closed")
            self.assertEqual(rec["rev"], rev)
        self.assertEqual(s.set_status("inc_nope_0001", "found"), (None, False))

    def test_update_links_in_one_rev(self):
        s = self.store()
        s.create("inc_link_0001", "sos")
        rec, changed = s.update("inc_link_0001", status="searching", mission_id=7)
        self.assertTrue(changed)
        self.assertEqual((rec["status"], rec["mission_id"], rec["rev"]), ("searching", 7, 2))
        _, changed = s.update("inc_link_0001", status="new", mission_id=7)
        self.assertFalse(changed)

    def test_offline_then_cloud_returns(self):
        """Neon down at creation -> local only, no errors; Neon back -> pushed once, ON CONFLICT semantics."""
        s = self.store()
        self.cloud.down = True
        rec, created = s.create("inc_off_0001", "sos", lat=43.4, lon=54.0)
        self.assertTrue(created)
        s.set_status("inc_off_0001", "searching")
        self.assertEqual(len(s.list()), 1)                  # list works with the cloud down
        self.assertEqual(s.sync_pending(), 0)               # and a sync pass does not blow up
        self.assertEqual(self.cloud.rows, {})
        self.cloud.down = False
        self.assertEqual(s.sync_pending(), 1)
        self.assertEqual(self.cloud.rows["inc_off_0001"]["status"], "searching")
        self.assertEqual(s.sync_pending(), 0)               # nothing pending any more
        self.assertEqual(len(s.list()), 1)                  # merged by uid: still exactly one

    def test_list_merges_cloud_and_local_without_either_or(self):
        s = self.store()
        self.cloud.rows["inc_cloud_0001"] = {"uid": "inc_cloud_0001", "kind": "lost", "status": "found", "rev": 4,
                                             "created_at": "2026-11-30T10:00:00+00:00",
                                             "updated_at": "2026-11-30T11:00:00+00:00", "lat": 1.0, "lon": 2.0}
        self.cloud.down = True
        s.create("inc_local_0001", "sos", lat=3, lon=4)     # local only
        self.cloud.down = False
        uids = {r["uid"] for r in s.list()}
        self.assertEqual(uids, {"inc_cloud_0001", "inc_local_0001"})
        # same uid on both sides -> one row, furthest status, highest rev
        self.cloud.rows["inc_local_0001"] = {"uid": "inc_local_0001", "kind": "sos", "status": "found", "rev": 1,
                                             "created_at": "2026-11-30T09:00:00+00:00",
                                             "updated_at": "2026-11-30T09:00:00+00:00", "lat": 3, "lon": 4}
        rows = [r for r in s.list() if r["uid"] == "inc_local_0001"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "found")

    def test_adopts_cloud_record_instead_of_duplicating(self):
        s = self.store()
        self.cloud.rows["inc_x_0001"] = {"uid": "inc_x_0001", "kind": "lost", "status": "searching", "rev": 3,
                                         "created_at": "2026-11-30T10:00:00+00:00",
                                         "updated_at": "2026-11-30T10:00:00+00:00"}
        rec, created = s.create("inc_x_0001", "lost")
        self.assertFalse(created)
        self.assertEqual(rec["status"], "searching")

    def test_merge_records(self):
        a = {"uid": "u", "status": "new", "rev": 5, "updated_at": "b", "lat": None}
        b = {"uid": "u", "status": "found", "rev": 2, "updated_at": "a", "lat": 9}
        m = merge_records(a, b)
        self.assertEqual((m["status"], m["rev"], m["updated_at"], m["lat"]), ("found", 5, "b", 9))

    def test_atomic_write_leaves_no_tmp(self):
        s = self.store(cloud=None)
        for i in range(5):
            s.create(f"inc_atom_{i:04d}", "lost")
        self.assertEqual([p.name for p in (self.t / "local").glob("*.tmp")], [])
        self.assertEqual(len(json.loads((self.t / "local" / "i2.json").read_text(encoding="utf-8"))), 5)


@unittest.skipIf(TestClient is None, "httpx not installed")
class TestIncidentApi(PlatformCase):
    def test_post_idempotent_and_get_is_tourist_safe(self):
        c = self.client
        body = {"uid": "inc_api_0001", "kind": "lost", "lat": 43.4, "lon": 54.0, "people": 2, "note": "секрет",
                "zone": {"rmax_km": 3.2}}
        r1 = c.post("/api/incidents", json=body).json()
        r2 = c.post("/api/incidents", json=body).json()
        self.assertTrue(r1["created"])
        self.assertFalse(r2["created"])
        self.assertEqual(r1["incident"]["rev"], r2["incident"]["rev"])
        listed = c.get("/api/incidents", headers=self.token()).json()["incidents"]
        self.assertEqual([i["uid"] for i in listed], ["inc_api_0001"])
        self.assertEqual(listed[0]["note"], "секрет")
        one = c.get("/api/incidents/inc_api_0001").json()["incident"]      # no token
        self.assertEqual(set(one), {"uid", "kind", "status", "rev", "created_at", "updated_at"})
        self.assertEqual(c.get("/api/incidents/inc_nope_0000").status_code, 404)

    def test_patch_needs_token_and_is_monotonic(self):
        c, h = self.client, self.token()
        c.post("/api/incidents", json={"uid": "inc_patch_001", "kind": "sos"})
        self.assertEqual(c.patch("/api/incidents/inc_patch_001", json={"status": "found"}).status_code, 401)
        r = c.patch("/api/incidents/inc_patch_001", json={"status": "found"}, headers=h).json()
        self.assertTrue(r["applied"])
        r = c.patch("/api/incidents/inc_patch_001", json={"status": "new"}, headers=h).json()
        self.assertFalse(r["applied"])
        self.assertEqual(r["incident"]["status"], "found")
        self.assertEqual(c.patch("/api/incidents/inc_patch_001", json={"status": "zzz"}, headers=h).status_code, 400)
        self.assertEqual(c.patch("/api/incidents/inc_missing_1", json={"status": "found"}, headers=h).status_code, 404)

    def test_post_validation(self):
        c = self.client
        self.assertEqual(c.post("/api/incidents", json={"kind": "weird"}).status_code, 400)
        self.assertEqual(c.post("/api/incidents", json={"uid": "bad uid"}).status_code, 400)
        self.assertEqual(c.post("/api/incidents", json={"note": "x" * 501}).status_code, 422)

    def test_works_when_cloud_is_down(self):
        self.cloud.down = True
        r = self.client.post("/api/incidents", json={"uid": "inc_down_0001", "kind": "lost"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get("/api/incidents", headers=self.token()).status_code, 200)


# =============================================================================== SOS merge / ids
class TestSosMerge(PlatformCase):
    def local_row(self, uid, rid, status="new", synced=False, created="2026-11-30T12:00:00+05:00"):
        return {"dispatch_id": rid, "id": rid, "uid": uid, "incident_uid": uid, "created_at": created,
                "lat": 43.4, "lon": 54.0, "maps_url": "u", "people": 2, "vehicle": "4WD", "water_l": 3,
                "incident": f"local {uid}", "text": "t", "status": status, "synced": synced}

    def cloud_row(self, uid, rid, status="new", created="2026-11-30T12:30:00+05:00"):
        return self.main._normalize_sos_row({"id": rid, "uid": uid, "incident_uid": uid, "created_at": created,
                                             "lat": 43.4, "lon": 54.0, "incident": f"cloud {uid}", "status": status})

    def test_local_only_sos_is_not_hidden_by_nonempty_cloud(self):
        """The old bug: any Neon row hid every SOS created while Neon was down."""
        main = self.main
        main._write_local_sos([self.local_row("inc_offline_01", 1)])
        with mock.patch.dict(os.environ, {"DATABASE_URL": "postgres://fake"}), \
                mock.patch.object(main, "_get_db_url", return_value="postgres://fake"), \
                mock.patch.object(main, "_fetch_neon_sos", return_value=[self.cloud_row("inc_cloud_01", 41)]):
            alerts = main.api_rescue_sos()["alerts"]
        self.assertEqual({a["uid"] for a in alerts}, {"inc_offline_01", "inc_cloud_01"})

    def test_same_uid_collapses_and_furthest_status_wins(self):
        main = self.main
        main._write_local_sos([self.local_row("inc_same_0001", 1, status="searching", synced=True)])
        with mock.patch.object(main, "_get_db_url", return_value="x"), \
                mock.patch.object(main, "_fetch_neon_sos", return_value=[self.cloud_row("inc_same_0001", 55, status="new")]):
            alerts = main.api_rescue_sos()["alerts"]
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["id"], 55)               # cloud id is canonical
        self.assertEqual(alerts[0]["status"], "searching")  # status set while the cloud was away survives

    def test_colliding_numeric_ids_of_different_records_both_listed(self):
        main = self.main
        main._write_local_sos([self.local_row("inc_a_000001", 3)])
        with mock.patch.object(main, "_get_db_url", return_value="x"), \
                mock.patch.object(main, "_fetch_neon_sos", return_value=[self.cloud_row("inc_b_000001", 3)]):
            alerts = main.api_rescue_sos()["alerts"]
        self.assertEqual(sorted(a["uid"] for a in alerts), ["inc_a_000001", "inc_b_000001"])

    def test_cloud_down_falls_back_to_local(self):
        main = self.main
        main._write_local_sos([self.local_row("inc_only_0001", 1)])
        with mock.patch.object(main, "_get_db_url", return_value="x"), \
                mock.patch.object(main, "_fetch_neon_sos", side_effect=ConnectionError("down")):
            alerts = main.api_rescue_sos()["alerts"]
        self.assertEqual([a["uid"] for a in alerts], ["inc_only_0001"])

    def test_sos_send_is_idempotent_by_uid_and_creates_incident(self):
        main = self.main
        form = main.SosForm(lat=43.415, lon=54.07, people=2, vehicle="Prado", water_l=5, incident="x", uid="inc_idem_0001")
        r1 = main.api_sos_send(form)
        r2 = main.api_sos_send(form)
        self.assertEqual(r1["incident_uid"], "inc_idem_0001")
        self.assertTrue(r2.get("duplicate"))
        self.assertEqual(r1["dispatch_id"], r2["dispatch_id"])
        self.assertEqual(len(main._read_local_sos()), 1)
        inc = main.INCIDENTS.get("inc_idem_0001")
        self.assertEqual((inc["kind"], inc["sos_id"], inc["lat"]), ("sos", r1["dispatch_id"], 43.415))

    def test_sos_send_accepts_incident_uid_alias_and_generates_when_missing(self):
        main = self.main
        r = main.api_sos_send(main.SosForm(lat=43.4, lon=54.0, incident_uid="inc_alias_0001"))
        self.assertEqual(r["incident_uid"], "inc_alias_0001")
        r = main.api_sos_send(main.SosForm(lat=43.4, lon=54.0))
        self.assertRegex(r["incident_uid"], r"^inc_[0-9a-z]+_[0-9a-z]{4}$")

    def test_patch_by_uid_hits_the_right_record_even_if_ids_collide(self):
        main = self.main
        main._write_local_sos([self.local_row("inc_p1_000001", 3), self.local_row("inc_p2_000001", 3)])
        main.api_rescue_sos_patch(3, main.SosPatchForm(status="resolved", uid="inc_p2_000001"))
        st = {r["uid"]: r["status"] for r in main._read_local_sos()}
        self.assertEqual(st, {"inc_p1_000001": "new", "inc_p2_000001": "resolved"})

    def test_patch_updates_incident_status_and_marks_dirty_offline(self):
        main = self.main
        main.api_sos_send(main.SosForm(lat=43.4, lon=54.0, uid="inc_pat_0001"))
        main.api_rescue_sos_patch(1, main.SosPatchForm(status="resolved", uid="inc_pat_0001"))
        self.assertEqual(main.INCIDENTS.get("inc_pat_0001")["status"], "closed")
        self.assertTrue(main._read_local_sos()[0].get("status_dirty"))

    def test_background_sync_pushes_unsynced_when_cloud_returns(self):
        main = self.main
        main.api_sos_send(main.SosForm(lat=43.4, lon=54.0, uid="inc_sync_0001"))
        self.assertIs(main._read_local_sos()[0]["synced"], False)
        self.cloud.down = True
        main.INCIDENTS.update("inc_sync_0001", status="found")
        self.cloud.down = False

        class Conn:
            def close(self):
                pass

        with mock.patch.object(main, "_get_db_url", return_value="x"), \
                mock.patch.object(main, "_neon_connect", return_value=Conn()), \
                mock.patch.object(main, "_sync_sos_neon", return_value=77) as push_sos:
            res = main._sync_pass()
        self.assertEqual(res["sos"], 1)
        self.assertGreaterEqual(res["incidents"], 1)
        push_sos.assert_called_once()
        row = main._read_local_sos()[0]
        self.assertTrue(row["synced"])
        self.assertEqual(row["neon_id"], 77)
        self.assertEqual(self.cloud.rows["inc_sync_0001"]["status"], "found")

    def test_sync_pass_is_silent_without_db(self):
        self.assertEqual(self.main._sync_pass(), {"incidents": 0, "sos": 0})


# =============================================================================== cells
class TestCells(unittest.TestCase):
    LAT, LON = 43.4251, 54.0603

    def run_r(self, r, profile="esp32cam"):
        cs = cellslib.make_cells(self.LAT, self.LON, r, profile)
        return cs, cellslib.pack_batteries(cs, profile)

    def test_profile_numbers(self):
        p = cellslib.PROFILES["esp32cam"]
        self.assertEqual(p["altitude_m"], 12)
        self.assertEqual(p["frame_m"], [12.2, 9.2])
        self.assertEqual((p["cell_m"], p["lane_m"], p["passes_per_cell"], p["speed_m_s"]), (40, 8, 5, 5))
        self.assertEqual(p["lane_overlap_pct"], 34)
        self.assertAlmostEqual(cellslib.cell_time_s(p), 62.4, places=1)
        self.assertEqual(p["status"], cellslib.ASSUMPTION)
        d = cellslib.PROFILES["dji_main"]
        self.assertEqual((d["altitude_m"], d["frame_m"]), (40, [55.0, 31.0]))

    def test_cell_counts_match_report_01(self):
        for r, n in ((100, 16), (150, 44), (300, 172), (600, 716)):
            self.assertEqual(len(self.run_r(r)[0]), n, r)

    def test_battery_counts_near_report_01(self):
        # report 01: 2 / 4 / ~17 / 60-80 (flat 70 s per cell); here real transfers + overhead: 2 / 5 / 18 / 72.
        self.assertEqual(len(self.run_r(100)[1]), 2)
        self.assertIn(len(self.run_r(150)[1]), (4, 5))
        self.assertTrue(15 <= len(self.run_r(300)[1]) <= 20)
        self.assertTrue(50 <= len(self.run_r(600)[1]) <= 90)

    def test_first_battery_is_about_eleven_cells(self):
        cs, packs = self.run_r(150)
        self.assertEqual(len(packs[0]["cells"]), 11)
        self.assertEqual(sum(1 for c in cs if c["battery"] == 1), 11)

    def test_every_cell_in_exactly_one_battery_and_budget_respected(self):
        budget = cellslib.PROFILES["esp32cam"]["battery_budget_min"] * 60
        for r in (60, 100, 150, 300):
            cs, packs = self.run_r(r)
            seen = [cid for b in packs for cid in b["cells"]]
            self.assertEqual(sorted(seen), sorted(c["id"] for c in cs), r)
            self.assertEqual(len(seen), len(set(seen)))
            for b in packs:
                self.assertLessEqual(b["time_s"], budget)
            for c in cs:
                self.assertEqual(sum(1 for b in packs if c["id"] in b["cells"]), 1)
                self.assertEqual(packs[c["battery"] - 1]["n"], c["battery"])

    def test_order_is_a_permutation_battery_major_and_close_first(self):
        cs, packs = self.run_r(150)
        orders = sorted(c["order"] for c in cs)
        self.assertEqual(orders, list(range(1, len(cs) + 1)))
        by_order = sorted(cs, key=lambda c: c["order"])
        self.assertEqual([c["battery"] for c in by_order], sorted(c["battery"] for c in cs))   # battery-major
        mean = lambda b: sum(c["dist_m"] for c in cs if c["battery"] == b) / sum(1 for c in cs if c["battery"] == b)
        self.assertLess(mean(1), mean(len(packs)))                       # nearest the incident flies first
        self.assertTrue(all(c["dist_m"] <= 150 for c in cs))            # nothing beyond the radius
        self.assertEqual(sorted(c["rank"] for c in cs), list(range(1, len(cs) + 1)))
        self.assertEqual([c["id"] for c in sorted(cs, key=lambda c: c["rank"])][:2], ["C01", "C02"])

    def test_serpentine_inside_battery(self):
        cs, packs = self.run_r(100)
        ids = {c["id"]: c for c in cs}
        seq = [ids[i] for i in packs[0]["cells"]]
        rows = [c["ij"][1] for c in seq]
        self.assertEqual(rows, sorted(rows))                              # row by row
        first_row = [c["ij"][0] for c in seq if c["ij"][1] == rows[0]]
        second = [c["ij"][0] for c in seq if c["ij"][1] == sorted(set(rows))[1]]
        if len(first_row) > 1 and len(second) > 1:
            self.assertEqual(first_row, sorted(first_row))
            self.assertEqual(second, sorted(second, reverse=True))        # direction flips

    def test_geometry_of_cells(self):
        cs, _ = self.run_r(100)
        c = cs[0]
        (s, w), (n, e) = c["bounds"]
        self.assertAlmostEqual((n - s) * 111320, 40, delta=0.2)
        import math
        self.assertAlmostEqual((e - w) * 111320 * math.cos(math.radians(self.LAT)), 40, delta=0.2)
        self.assertTrue(s < c["center"][0] < n and w < c["center"][1] < e)
        self.assertEqual(c["size_m"], 40)

    def test_far_batteries_relocate_landing(self):
        _, packs = self.run_r(600)
        self.assertFalse(packs[0]["relocate_landing"])
        self.assertTrue(packs[-1]["relocate_landing"])
        for b in packs:
            self.assertEqual(b["relocate_landing"], b["mean_dist_m"] > 250)

    def test_dji_profile_runs(self):
        cs, packs = self.run_r(300, "dji_main")
        self.assertGreater(len(cs), 0)
        self.assertEqual(sorted(i for b in packs for i in b["cells"]), sorted(c["id"] for c in cs))


@unittest.skipIf(TestClient is None, "httpx not installed")
class TestCellsApi(PlatformCase):
    def make_incident(self, uid="inc_cells_001"):
        self.client.post("/api/incidents", json={"uid": uid, "kind": "sos", "lat": 43.4251, "lon": 54.0603})
        return uid

    def test_endpoint_contract(self):
        uid = self.make_incident()
        self.assertEqual(self.client.get(f"/api/incidents/{uid}/cells").status_code, 401)
        r = self.client.get(f"/api/incidents/{uid}/cells?radius_m=150&profile=esp32cam", headers=self.token()).json()
        for key in ("profile", "assumptions", "cells", "batteries", "coverage", "note", "camera"):
            self.assertIn(key, r)
        self.assertEqual(r["profile"], "esp32cam")
        self.assertEqual(r["camera"]["status"], cellslib.ASSUMPTION)
        self.assertEqual(r["camera"]["frame_m"], [12.2, 9.2])
        c0 = r["cells"][0]
        self.assertEqual(set(c0), {"id", "center", "size_m", "bounds", "order", "battery"})
        self.assertEqual(len(r["cells"]), 44)
        self.assertEqual(r["coverage"]["cells_total"], 44)
        self.assertEqual(r["coverage"]["radius_m"], 150)
        self.assertEqual(r["coverage"]["cells_per_battery"], 11)
        self.assertEqual(r["coverage"]["covered_by_one_battery_radius_m"], 60)
        self.assertEqual(r["batteries"], max(c["battery"] for c in r["cells"]))
        self.assertEqual([c["order"] for c in r["cells"]], list(range(1, 45)))

    def test_errors(self):
        uid = self.make_incident()
        h = self.token()
        self.assertEqual(self.client.get(f"/api/incidents/{uid}/cells?profile=nope", headers=h).status_code, 400)
        self.assertEqual(self.client.get(f"/api/incidents/{uid}/cells?radius_m=5", headers=h).status_code, 400)
        self.assertEqual(self.client.get("/api/incidents/inc_missing_1/cells", headers=h).status_code, 404)
        self.client.post("/api/incidents", json={"uid": "inc_nocoord_1", "kind": "lost"})
        r = self.client.get("/api/incidents/inc_nocoord_1/cells", headers=h)
        self.assertEqual((r.status_code, r.json()["error"]), (400, "coords_required"))


# =============================================================================== active_cells.json
@unittest.skipIf(TestClient is None, "httpx not installed")
class TestActiveCells(PlatformCase):
    def start_mission(self, uid="inc_mis_00001"):
        main = self.main
        self.client.post("/api/incidents", json={"uid": uid, "kind": "sos", "lat": 43.415, "lon": 54.07})
        res = main.api_create_drone_mission(main.DroneMissionForm(
            description="человек в черной футболке", incident_uid=uid, target_lat=43.415, target_lon=54.07))
        return uid, res["mission"]

    def test_mission_links_incident(self):
        uid, m = self.start_mission()
        self.assertEqual(m["incident_uid"], uid)
        inc = self.main.INCIDENTS.get(uid)
        self.assertEqual((inc["status"], inc["mission_id"]), ("searching", m["id"]))
        active = json.loads(self.main.ACTIVE_MISSION_FILE.read_text(encoding="utf-8"))
        self.assertEqual(active["incident_uid"], uid)

    def test_mission_derives_incident_from_sos_id(self):
        main = self.main
        s = main.api_sos_send(main.SosForm(lat=43.4, lon=54.0, uid="inc_fromsos_01"))
        res = main.api_create_drone_mission(main.DroneMissionForm(
            description="d", sos_id=s["dispatch_id"], target_lat=43.4, target_lon=54.0))
        self.assertEqual(res["mission"]["incident_uid"], "inc_fromsos_01")

    def test_resolved_sos_is_not_pulled_back_to_searching(self):
        main = self.main
        s = main.api_sos_send(main.SosForm(lat=43.4, lon=54.0, uid="inc_resolved_1"))
        main.api_rescue_sos_patch(s["dispatch_id"], main.SosPatchForm(status="resolved", uid="inc_resolved_1"))
        main.api_create_drone_mission(main.DroneMissionForm(description="d", sos_id=s["dispatch_id"],
                                                            target_lat=43.4, target_lon=54.0))
        self.assertEqual(main._read_local_sos()[0]["status"], "resolved")
        self.assertEqual(main.INCIDENTS.get("inc_resolved_1")["status"], "closed")

    def test_writes_file_in_contract_format(self):
        uid, m = self.start_mission()
        h = self.token()
        url = f"/api/drone/missions/{m['id']}/cell"
        self.assertEqual(self.client.post(url, json={"cell_id": "C07", "state": "flying"}).status_code, 401)
        r = self.client.post(url, json={"cell_id": "C07", "state": "flying"}, headers=h)
        self.assertEqual(r.status_code, 200)
        doc = json.loads(self.main.ACTIVE_CELLS_FILE.read_text(encoding="utf-8"))
        self.assertEqual(set(doc), {"mission_id", "incident_uid", "updated_at", "current", "cells"})
        self.assertEqual((doc["mission_id"], doc["incident_uid"]), (m["id"], uid))
        self.assertEqual(set(doc["current"]), {"cell_id", "state", "marked_at"})
        self.assertEqual(doc["current"]["cell_id"], "C07")
        self.assertEqual(doc["current"]["state"], "flying")
        self.assertEqual(doc["cells"], {"C07": "flying"})
        self.client.post(url, json={"cell_id": "C07", "state": "done"}, headers=h)
        self.client.post(url, json={"cell_id": "C08", "state": "flying"}, headers=h)
        self.client.post(url, json={"cell_id": "C08", "state": "skipped"}, headers=h)
        doc = json.loads(self.main.ACTIVE_CELLS_FILE.read_text(encoding="utf-8"))
        self.assertEqual(doc["cells"], {"C07": "done", "C08": "skipped"})
        self.assertEqual(doc["current"]["cell_id"], "C08")
        self.assertEqual([p.name for p in (self.t / "esp32").glob("*.tmp")], [])      # atomic: no leftovers

    def test_validation(self):
        _, m = self.start_mission()
        h, url = self.token(), f"/api/drone/missions/{m['id']}/cell"
        self.assertEqual(self.client.post(url, json={"cell_id": "C07", "state": "teleported"}, headers=h).status_code, 400)
        self.assertEqual(self.client.post(url, json={"cell_id": "../x", "state": "done"}, headers=h).status_code, 400)
        self.assertEqual(self.client.post("/api/drone/missions/999/cell", json={"cell_id": "C01", "state": "done"},
                                          headers=h).status_code, 404)
        self.assertFalse(self.main.ACTIVE_CELLS_FILE.exists())

    def test_new_mission_resets_marks_and_state_hides_old_ones(self):
        main = self.main
        uid, m1 = self.start_mission()
        h = self.token()
        self.client.post(f"/api/drone/missions/{m1['id']}/cell", json={"cell_id": "C01", "state": "done"}, headers=h)
        st = self.client.get("/api/drone/state", headers=h).json()
        self.assertEqual(st["cells"], {"C01": "done"})
        self.assertEqual(st["cells_current"]["cell_id"], "C01")
        res = main.api_create_drone_mission(main.DroneMissionForm(description="другой", incident_uid=uid,
                                                                  target_lat=43.4, target_lon=54.0))
        doc = json.loads(main.ACTIVE_CELLS_FILE.read_text(encoding="utf-8"))
        self.assertEqual((doc["mission_id"], doc["cells"], doc["current"]), (res["mission"]["id"], {}, None))
        st = self.client.get("/api/drone/state", headers=h).json()
        self.assertEqual(st["cells"], {})
        # marks written for a different mission id are not shown for the active one
        main._write_cells_file(9999, None, None, {"C05": "done"})
        self.assertEqual(self.client.get("/api/drone/state", headers=h).json()["cells"], {})

    def test_mission_create_does_not_create_the_file_by_itself(self):
        self.start_mission()
        self.assertFalse(self.main.ACTIVE_CELLS_FILE.exists())

    def test_state_matches_carry_location_fields(self):
        alerts = [
            {"timestamp": "2026-11-30T20:00:00", "description": "a", "confidence": 90, "provider": "Gemini",
             "coordinates": {"lat": 43.4, "lon": 54.0, "maps_url": "u"}, "location": {"kind": "cell", "cell_id": "C07"}},
            {"timestamp": "2026-11-30T20:01:00", "description": "b", "confidence": 80, "provider": "Offline-Color",
             "coordinates": {"lat": 43.4, "lon": 54.0, "maps_url": "u"}},
        ]
        (self.t / "esp32" / "alerts.json").write_text(json.dumps(alerts), encoding="utf-8")
        st = self.client.get("/api/drone/state", headers=self.token()).json()
        by_desc = {m["description"]: m for m in st["matches"]}
        self.assertEqual((by_desc["a"]["cell_id"], by_desc["a"]["loc_kind"], by_desc["a"]["location_is_estimate"]),
                         ("C07", "cell", True))
        self.assertEqual((by_desc["b"]["cell_id"], by_desc["b"]["loc_kind"], by_desc["b"]["location_is_estimate"]),
                         (None, "sector_center", True))


# =============================================================================== static 3D / mime
class TestStatic(PlatformCase):
    def test_mimetypes_registered(self):
        for name, part in (("a.js", "javascript"), ("a.mjs", "javascript"), ("a.json", "json"),
                           ("a.woff2", "woff2"), ("a.geojson", "json")):
            self.assertIn(part, mimetypes.guess_type(name)[0], name)

    def test_3d_mounted_only_if_directory_exists(self):
        mounted = any(getattr(r, "path", None) == "/3d" for r in self.main.app.routes)
        self.assertEqual(mounted, (self.main.STATIC / "3d").is_dir() and os.environ.get("SAFETRIP_3D", "1") != "0")


class TestDroneStateTimezoneCompare(PlatformCase):
    def test_utc_finding_after_local_mission_sets_match_found(self):
        main = self.main
        h = self.token()
        # Mission created at 15:00 local (+05:00) == 10:00 UTC
        mission = {
            "id": 1,
            "status": "searching",
            "description": "красная куртка",
            "target_lat": 43.4,
            "target_lon": 54.0,
            "created_at": "2026-11-30T15:00:00+05:00",
            "updated_at": "2026-11-30T15:00:00+05:00",
        }
        main._write_json_atomic(main.ACTIVE_MISSION_FILE, mission)
        # Finding detected 5 minutes LATER in UTC: 10:05:00+00:00 (string [:19] '2026-11-30T10:05:00' < '2026-11-30T15:00:00')
        alerts = [
            {
                "timestamp": "2026-11-30T10:05:00+00:00",
                "description": "красная куртка",
                "confidence": 92,
                "provider": "Gemini",
                "coordinates": {"lat": 43.4, "lon": 54.0, "maps_url": "u"},
            }
        ]
        (self.t / "esp32" / "alerts.json").write_text(json.dumps(alerts), encoding="utf-8")
        st = self.client.get("/api/drone/state", headers=h).json()
        self.assertTrue(st["active_mission"]["match_found"])

    def test_naive_utc_finding_before_local_mission_does_not_set_match_found(self):
        main = self.main
        h = self.token()
        # Mission created at 15:00 local (+05:00) == 10:00 UTC
        mission = {
            "id": 2,
            "status": "searching",
            "description": "синяя куртка",
            "target_lat": 43.4,
            "target_lon": 54.0,
            "created_at": "2026-11-30T15:00:00+05:00",
            "updated_at": "2026-11-30T15:00:00+05:00",
        }
        main._write_json_atomic(main.ACTIVE_MISSION_FILE, mission)
        # Finding detected earlier at 09:50:00 naive (treated as UTC: 09:50 UTC < 10:00 UTC)
        alerts = [
            {
                "timestamp": "2026-11-30T09:50:00",
                "description": "синяя куртка",
                "confidence": 85,
                "provider": "Offline-Color",
                "coordinates": {"lat": 43.4, "lon": 54.0, "maps_url": "u"},
            }
        ]
        (self.t / "esp32" / "alerts.json").write_text(json.dumps(alerts), encoding="utf-8")
        st = self.client.get("/api/drone/state", headers=h).json()
        self.assertFalse(st["active_mission"]["match_found"])


class TestCriticalReviewFixes(PlatformCase):
    def start_mission(self, uid="inc_mis_00001"):
        main = self.main
        self.client.post("/api/incidents", json={"uid": uid, "kind": "sos", "lat": 43.415, "lon": 54.07})
        res = main.api_create_drone_mission(main.DroneMissionForm(
            description="человек в черной футболке", incident_uid=uid, target_lat=43.415, target_lon=54.07))
        return uid, res["mission"]

    def test_atomic_write_retries_on_windows_permission_error(self):
        main = self.main
        tp = self.t / "esp32" / "active_mission.json"
        tp.write_text("{}", encoding="utf-8")
        calls = {"n": 0}
        real_replace = os.replace

        def flaky_replace(src, dst):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise PermissionError(13, "Access is denied", str(dst))
            return real_replace(src, dst)

        with unittest.mock.patch("os.replace", side_effect=flaky_replace):
            main._write_json_atomic(tp, {"id": 7, "status": "searching"})
        self.assertGreaterEqual(calls["n"], 3)
        self.assertEqual(json.loads(tp.read_text(encoding="utf-8"))["id"], 7)
        self.assertEqual([p.name for p in (self.t / "esp32").glob("*.tmp")], [])

    def test_incident_store_write_retries_on_windows_permission_error(self):
        calls = {"n": 0}
        real_replace = os.replace

        def flaky_replace(src, dst):
            calls["n"] += 1
            if calls["n"] == 1:
                raise PermissionError(13, "Access is denied", str(dst))
            return real_replace(src, dst)

        with unittest.mock.patch("os.replace", side_effect=flaky_replace):
            rec, created = self.main.INCIDENTS.create("inc_retry_01", "sos", lat=43.4, lon=54.0)
        self.assertTrue(created)
        self.assertEqual(rec["uid"], "inc_retry_01")
        self.assertGreaterEqual(calls["n"], 2)

    def test_stale_mission_cell_mark_returns_409_and_preserves_current_cells(self):
        uid1, m1 = self.start_mission()
        h = self.token()
        r_m2 = self.client.post(
            "/api/drone/missions",
            json={"description": "новая миссия", "target_lat": 43.45, "target_lon": 54.05},
            headers=h,
        )
        m2 = r_m2.json()["mission"]
        self.assertNotEqual(m1["id"], m2["id"])
        # Mark C01 on active m2
        r_ok = self.client.post(
            f"/api/drone/missions/{m2['id']}/cell",
            json={"cell_id": "C01", "state": "done"},
            headers=h,
        )
        self.assertEqual(r_ok.status_code, 200)
        # Attempt to mark cell on superseded m1 -> must be 409 and NOT overwrite m2's cells
        r_stale = self.client.post(
            f"/api/drone/missions/{m1['id']}/cell",
            json={"cell_id": "C02", "state": "flying"},
            headers=h,
        )
        self.assertEqual(r_stale.status_code, 409)
        doc = json.loads(self.main.ACTIVE_CELLS_FILE.read_text(encoding="utf-8"))
        self.assertEqual(doc["mission_id"], m2["id"])
        self.assertEqual(doc["cells"], {"C01": "done"})
        # Also mismatched incident_uid on active mission m2 -> 409
        r_bad_uid = self.client.post(
            f"/api/drone/missions/{m2['id']}/cell",
            json={"cell_id": "C03", "state": "flying", "incident_uid": uid1},
            headers=h,
        )
        self.assertEqual(r_bad_uid.status_code, 409)

    def test_stale_mission_stop_returns_409_and_does_not_stop_active_mission(self):
        _, m1 = self.start_mission()
        h = self.token()
        m2 = self.client.post(
            "/api/drone/missions",
            json={"description": "активная миссия 2", "target_lat": 43.45, "target_lon": 54.05},
            headers=h,
        ).json()["mission"]
        # Stopping old superseded mission m1 must return 409 and keep m2 searching
        r_stop_old = self.client.post(f"/api/drone/missions/{m1['id']}/stop", headers=h)
        self.assertEqual(r_stop_old.status_code, 409)
        active = json.loads(self.main.ACTIVE_MISSION_FILE.read_text(encoding="utf-8"))
        self.assertEqual(active["id"], m2["id"])
        self.assertEqual(active["status"], "searching")


class TestImportantReviewFixes(PlatformCase):
    def test_windows_backslash_relative_photo_path_resolved_against_esp32_dir(self):
        matches_dir = self.t / "esp32" / "matches"
        matches_dir.mkdir(parents=True, exist_ok=True)
        img_file = matches_dir / "MATCH_win_test.jpg"
        img_file.write_bytes(b"\xff\xd8\xff\xe0FAKEJPEG")
        alerts = [
            {
                "timestamp": "2026-11-30T12:00:00+00:00",
                "description": "красная куртка",
                "confidence": 91,
                "provider": "Gemini",
                "photo_path": r"matches\MATCH_win_test.jpg",
                "coordinates": {"lat": 43.4, "lon": 54.0, "maps_url": "u"},
            }
        ]
        (self.t / "esp32" / "alerts.json").write_text(json.dumps(alerts), encoding="utf-8")
        st = self.client.get("/api/drone/state", headers=self.token()).json()
        self.assertEqual(len(st["matches"]), 1)
        self.assertIsNotNone(st["matches"][0]["photo_base64"])

    def test_verify_token_accepts_uppercase_hex_signature(self):
        tok, exp = auth.issue_token("Оператор", now=1000, secret=TEST_SECRET)
        p64, sig = tok.split(".")
        upper_tok = f"{p64}.{sig.upper()}"
        payload = auth.verify_token(upper_tok, now=1001, secret=TEST_SECRET)
        self.assertIsNotNone(payload)
        self.assertEqual(payload["exp"], exp)

    def test_incident_merge_records_timezone_aware_updated_at(self):
        from safetrip.incidents import merge_records
        # a updated at 15:00+05:00 (10:00 UTC), b updated at 10:05+00:00 (10:05 UTC, later!)
        a = {"uid": "inc_tz_1", "kind": "sos", "status": "new", "rev": 2, "updated_at": "2026-11-30T15:00:00+05:00"}
        b = {"uid": "inc_tz_1", "kind": "sos", "status": "assigned", "rev": 2, "updated_at": "2026-11-30T10:05:00+00:00"}
        merged = merge_records(a, b)
        self.assertEqual(merged["updated_at"], "2026-11-30T10:05:00+00:00")

    def test_index_html_escapes_sos_map_tooltip_and_relay_checkin(self):
        html = (self.main.BASE / "web" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("m.bindTooltip(`#${a.id}: ${a.incident.slice(0, 48)}`", html)
        self.assertIn("esc(a.incident.slice(0, 48))", html)


class TestNoSilentAktauCoordinates(PlatformCase):
    def test_normalize_sos_row_without_coords_returns_none_and_estimate_flag(self):
        norm = self.main._normalize_sos_row({"id": 99, "uid": "inc_nocoords_1", "incident": "без координат"})
        self.assertIsNone(norm["lat"])
        self.assertIsNone(norm["lon"])
        self.assertEqual(norm["maps_url"], "")
        self.assertEqual(norm["loc_kind"], "unknown")
        self.assertTrue(norm["location_is_estimate"])

    def test_create_drone_mission_without_coords_does_not_substitute_aktau(self):
        res = self.main.api_create_drone_mission(self.main.DroneMissionForm(description="тест без координат"))
        m = res["mission"]
        self.assertIsNone(m["target_lat"])
        self.assertIsNone(m["target_lon"])
        self.assertEqual(m["loc_kind"], "unknown")
        self.assertTrue(m["location_is_estimate"])

    def test_drone_state_alert_without_coords_is_unknown_not_aktau(self):
        alerts = [
            {
                "timestamp": "2026-11-30T20:00:00+00:00",
                "description": "находка без координат",
                "confidence": 85,
                "provider": "Offline-Color",
                "coordinates": {},
            }
        ]
        (self.t / "esp32" / "alerts.json").write_text(json.dumps(alerts), encoding="utf-8")
        st = self.client.get("/api/drone/state", headers=self.token()).json()
        mt = st["matches"][0]
        self.assertIsNone(mt["lat"])
        self.assertIsNone(mt["lon"])
        self.assertEqual(mt["loc_kind"], "unknown")
        self.assertTrue(mt["location_is_estimate"])


import shutil as _shutil


class TestT18ThreeDUrlRouteContract(PlatformCase):
    @unittest.skipUnless(_shutil.which("node"), "node не установлен (офлайн-контейнер без Node); проверяется в e2e CI и локально")
    def test_trip_js_decodes_and_builds_url3d_route_payload_from_index_html(self):
        import subprocess
        # Exact payload shape produced by url3dRoute(r) in safetrip_app/web/index.html:
        # {v:1, nodes:["aktau","shetpe","bozzhyra"], pts:[{id,lat,lon},...], risk:"red", start_at:"...", factors:[{code,day,evidence}]}
        payload = {
            "v": 1,
            "nodes": ["aktau", "shetpe", "bozzhyra"],
            "pts": [
                {"id": "aktau", "lat": 43.6532, "lon": 51.1975},
                {"id": "shetpe", "lat": 44.1667, "lon": 52.1167},
                {"id": "bozzhyra", "lat": 43.4150, "lon": 54.0700},
            ],
            "risk": "red",
            "start_at": "2026-12-01T07:00",
            "factors": [
                {"code": "sor_wet", "day": 1, "evidence": {"rain_72h_mm": 6.5, "segment": "shetpe-bozzhyra"}},
                {"code": "fuel_gap", "day": 1, "evidence": {"distance_km": 290, "available_range_km": 250}},
            ],
        }
        import base64
        b64 = base64.urlsafe_b64encode(json.dumps(payload, ensure_ascii=False).encode("utf-8")).decode("ascii").rstrip("=")
        trip_js_url = (self.main.BASE / "static" / "3d" / "trip.js").resolve().as_uri()
        js_code = (
            f"import({json.dumps(trip_js_url)}).then(m => {{"
            f"  const obj = m.decodeTrip({json.dumps(b64)});"
            f"  const built = m.buildTrip(obj);"
            f"  console.log(JSON.stringify({{nodes: built.nodes.length, features: built.route.features.length, risk: built.risk, risks: built.risks.features.length, loose: built.loose.length}}));"
            f"}}).catch(e => {{ console.error(e.message); process.exit(1); }});"
        )
        proc = subprocess.run(["node", "-e", js_code], capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 0, f"trip.js failed on url3dRoute payload: {proc.stderr}")
        out = json.loads(proc.stdout.strip())
        self.assertEqual(out["nodes"], 3)
        self.assertEqual(out["features"], 2)
        self.assertEqual(out["risk"], "danger")
        self.assertGreaterEqual(out["risks"] + out["loose"], 2)


class TestT19DroneMapHonesty(PlatformCase):
    def test_index_html_has_no_circling_drone_animation_and_uses_l10n_no_gps_label(self):
        html = (self.main.BASE / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn("drone_no_gps", html)
        self.assertIn("Положение дрона неизвестно (нет бортового GPS)", html)
        self.assertNotIn("startDroneAnimation(lat, lon)", html)
        self.assertIn("rmax_km", html)


class TestT20CloseIncidentFromConsole(PlatformCase):
    def test_incident_close_monotonic_and_no_rollback(self):
        h = self.token()
        uid = "inc_t20_close_1"
        r = self.client.post("/api/sos/send", json={"uid": uid, "lat": 43.415, "lon": 54.07, "incident": "тест закрытия"})
        self.assertEqual(r.status_code, 200)
        for st in ("assigned", "searching", "found", "closed"):
            pr = self.client.patch(f"/api/incidents/{uid}", headers=h, json={"status": st})
            self.assertEqual(pr.status_code, 200, f"failed advancing to {st}: {pr.text}")
            self.assertEqual(pr.json()["incident"]["status"], st)
        # No rollback if already closed (backend may return 409 or 200 keeping status="closed")
        back = self.client.patch(f"/api/incidents/{uid}", headers=h, json={"status": "found"})
        self.assertIn(back.status_code, (200, 409))
        cur = self.client.get(f"/api/incidents/{uid}", headers=h).json()["incident"]
        self.assertEqual(cur["status"], "closed")

    def test_index_html_mark_sos_resolved_closes_incident_with_retry_queue(self):
        html = (self.main.BASE / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn("/api/incidents/", html)
        self.assertIn("res_outbox", html)

    def test_design_layers_and_incident_thread(self):
        html = (self.main.BASE / "web" / "index.html").read_text(encoding="utf-8")
        for css in ("safetrip.css", "tourist.css", "console.css", "thread.css"):
            self.assertIn(f"/static/shared/{css}", html)
            self.assertTrue((self.main.BASE / "static" / "shared" / css).exists(), css)
        self.assertIn('id="thread"', html)
        for step in ("prevent", "field", "console", "drone", "find"):
            self.assertIn(f'data-step="{step}"', html)
            self.assertEqual(html.count(f'th_{step}:'), 3)   # RU/KK/EN
        # у туриста тоже есть SESSION: роль определяется по видимой навигации спасателя
        self.assertIn('$("rescuerNav")', html[html.index("function threadNow"):][:400])

    def test_one_system_console_3d_live_link(self):
        """Пульт → 3D/VR: та же сетка с сервера, те же отметки пилота и находки; токен не в URL."""
        html = (self.main.BASE / "web" / "index.html").read_text(encoding="utf-8")
        js = (self.main.BASE / "static" / "3d" / "safety.js").read_text(encoding="utf-8")
        self.assertIn('class="link3d live3d"', html)
        self.assertIn('rel="opener"', html)                       # sessionStorage со сменой копируется в 3D
        self.assertIn("/api/incidents/${encodeURIComponent(inc)}/cells?radius_m=150&profile=esp32cam", js)
        self.assertIn("radius_m=150&profile=esp32cam", html)        # тот же радиус и профиль, что на пульте
        self.assertIn("'/api/drone/state'", js)
        self.assertIn("X-Shift-Token", js)
        self.assertNotIn("token=", js)                              # токен никогда не уходит в URL
        for k in ("liveOn", "liveLost", "liveAuth", "liveSeen", "liveFind"):
            self.assertEqual(js.count(k + ":"), 3, k)               # RU/KK/EN

    def test_tourist_tracks_own_incident_status(self):
        html = (self.main.BASE / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn("function pollMyIncident", html)
        self.assertIn('INC_FLOW = ["new", "assigned", "searching", "found", "closed"]', html)
        for st in ("new", "assigned", "searching", "found", "closed"):
            self.assertEqual(html.count(f"trk_{st}:"), 3, st)
        # статус туриста читается открытым GET без токена и без координат
        r = self.client.post("/api/incidents", json={"uid": "inc_track_t1", "kind": "sos", "lat": 43.4, "lon": 54.0})
        self.assertIn(r.status_code, (200, 201))
        j = self.client.get("/api/incidents/inc_track_t1").json()
        self.assertEqual(j["incident"]["status"], "new")
        self.assertNotIn("lat", j["incident"])

    def test_closing_incident_stops_its_drone_mission(self):
        tok = self.client.post("/api/auth/login", json={"role": "rescuer", "name": "t", "code": "1120"}).json().get("token")
        h = {"X-Shift-Token": tok} if tok else {}
        uid = "inc_close_t1"
        self.client.post("/api/incidents", json={"uid": uid, "kind": "sos", "lat": 43.4, "lon": 54.0})
        m = self.client.post("/api/drone/missions", json={"description": "x", "incident_uid": uid, "target_lat": 43.4, "target_lon": 54.0}, headers=h).json()
        self.assertTrue(m.get("ok"), m)
        self.client.patch(f"/api/incidents/{uid}", json={"status": "closed"}, headers=h)
        st = self.client.get("/api/drone/state", headers=h).json()
        am = st.get("active_mission") or {}
        self.assertNotEqual(am.get("status"), "searching")

if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(TestClient is None, "httpx not installed")
class TestAskContextFromUi(PlatformCase):
    """The UI always sends «Я здесь» / «Цель» (defaults Aktau / Shetpe); places named in the question win."""

    def ask(self, q, lang="ru", node="aktau", target="shetpe"):
        r = self.client.post("/api/ask", json={"lang": lang, "question": q, "node": node, "target": target})
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_nearest_service_counts_from_named_place(self):
        r = self.ask("where is the nearest hospital from Tuzbayir salt flat?", lang="en")
        calc = next(v for k, v in r["calc"].items() if k.endswith("#nearest_medical"))
        self.assertEqual(calc["from"], "tuzbair")

    def test_route_to_one_named_place_starts_at_my_location(self):
        r = self.ask("как доехать до Бозжыры?")
        calc = next(v for k, v in r["calc"].items() if k.endswith("#route"))
        self.assertEqual((calc["from"], calc["to"]), ("aktau", "bozzhyra"))

    def test_route_between_two_named_places_ignores_selectors(self):
        r = self.ask("Ақтаудан Бекет-Атаға қалай баруға болады?", lang="kk", node="zhanaozen")
        calc = next(v for k, v in r["calc"].items() if k.endswith("#route"))
        self.assertEqual((calc["from"], calc["to"]), ("aktau", "beket_ata"))

    def test_no_place_in_question_uses_selector(self):
        r = self.ask("где ближайшая заправка?", node="tuzbair")
        calc = next(v for k, v in r["calc"].items() if k.endswith("#nearest_fuel"))
        self.assertEqual(calc["from"], "tuzbair")


@unittest.skipIf(TestClient is None, "httpx not installed")
class TestAskPlainPhrasing(PlatformCase):
    """Plain tourist phrasing on the site (found in the final team check)."""

    def ask(self, q):
        r = self.client.post("/api/ask", json={"lang": "ru", "question": q, "node": "aktau", "target": "shetpe"})
        return r.json()

    def test_kak_poekhat_is_a_route(self):
        r = self.ask("как поехать на бозжыра")
        self.assertFalse(r["abstained"])
        self.assertTrue(any(k.endswith("#route") for k in r["calc"]))

    def test_one_car_without_verb(self):
        r = self.ask("можно ли на Бозжыру одной машиной?")
        self.assertFalse(r["abstained"])
        self.assertIn("kb:mitigation:second_vehicle", r["citations"])
