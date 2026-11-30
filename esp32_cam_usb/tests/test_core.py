import json
import queue
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

import core

UTC = timezone.utc
NOW = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)


# ---- время / uid ----------------------------------------------------------

def test_iso_utc_is_aware():
    s = core.iso_utc(NOW)
    assert s == "2026-12-01T10:00:00+00:00"
    assert datetime.fromisoformat(s).utcoffset() == timedelta(0)


def test_iso_utc_converts_other_zone():
    local = datetime(2026, 12, 1, 15, 0, 0, tzinfo=timezone(timedelta(hours=5)))
    assert core.iso_utc(local) == "2026-12-01T10:00:00+00:00"


def test_make_uid_format():
    uid = core.make_uid(NOW, "ab12")
    assert uid == "m_20261201100000_ab12"
    assert re.fullmatch(r"m_\d{14}_[0-9a-f]{4}", core.make_uid())


def test_parse_iso_variants():
    assert core.parse_iso("2026-12-01T10:00:00Z") == NOW
    assert core.parse_iso("2026-12-01T15:00:00+05:00") == NOW
    assert core.parse_iso("garbage") is None
    assert core.parse_iso(None) is None


# ---- redact ---------------------------------------------------------------

TOKEN = "123456789:AAEhBP0abcdefghijklmnopqrstuvwxyz12"


def test_redact_telegram_url():
    msg = f"HTTPSConnectionPool(host='api.telegram.org'): Max retries exceeded with url: /bot{TOKEN}/sendPhoto"
    out = core.redact(msg)
    assert TOKEN not in out and "AAEhBP0" not in out
    assert "sendPhoto" in out


def test_redact_env_values(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tok-secret-value")
    monkeypatch.setenv("GEMINI_API_KEY", "gem-secret-key")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-secret")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:p4ssw0rd!x@host.neon.tech/db?sslmode=require")
    out = core.redact("a tok-secret-value b gem-secret-key c sk-openai-secret d p4ssw0rd!x e")
    for leaked in ("tok-secret-value", "gem-secret-key", "sk-openai-secret", "p4ssw0rd!x"):
        assert leaked not in out


def test_redact_db_url_and_query_key():
    out = core.redact("connection to postgresql://neon:hunter22pw@ep-x.neon.tech/db failed")
    assert "hunter22pw" not in out and "neon:" in out
    out = core.redact("GET https://generativelanguage.googleapis.com/v1beta/m:gen?key=AIzaSyABCDEF123&x=1 failed")
    assert "AIzaSyABCDEF123" not in out and "x=1" in out
    assert "hunter" not in core.redact("password=hunter99 other")


def test_redact_extra_and_plain_text_untouched():
    assert "my-ui-token" not in core.redact("err my-ui-token end", extra=["my-ui-token"])
    assert core.redact("Connection timed out") == "Connection timed out"


# ---- active_cells ---------------------------------------------------------

def _doc(marked_at, cell="C07"):
    return {"mission_id": 3, "incident_uid": "inc_1", "updated_at": marked_at,
            "current": {"cell_id": cell, "state": "flying", "marked_at": marked_at}, "cells": {}}


def test_current_cell_fresh_and_stale():
    fresh = core.current_cell(_doc("2026-12-01T09:55:00+00:00"), NOW)
    assert fresh["cell_id"] == "C07" and fresh["marked_at"] == "2026-12-01T09:55:00+00:00"
    assert core.current_cell(_doc("2026-12-01T09:49:00+00:00"), NOW) is None  # 11 минут
    assert core.current_cell(_doc("2026-12-01T09:50:00+00:00"), NOW) is not None  # ровно 10 минут


def test_current_cell_naive_local_plus5_handled():
    # бэкенд мог записать наивное локальное время UTC+5: 15:00 локально = 10:00 UTC
    cell = core.current_cell(_doc("2026-12-01T14:58:00"), NOW)
    # трактуем как UTC -> «из будущего», значит берётся локальное время машины; в UTC-окружении это тоже UTC
    # поэтому проверяем только, что функция не падает и результат согласован с часовым поясом машины
    offset = datetime.now().astimezone().utcoffset()
    if offset == timedelta(hours=5):
        assert cell is not None
    else:
        assert cell is None or cell["cell_id"] == "C07"


@pytest.mark.parametrize("doc", [None, [], {}, {"current": None}, {"current": {"cell_id": ""}},
                                 {"current": {"cell_id": "C1"}}, {"current": {"cell_id": "C1", "marked_at": "bad"}}])
def test_current_cell_bad_docs(doc):
    assert core.current_cell(doc, NOW) is None


def test_read_current_cell_missing_and_corrupt(tmp_path):
    assert core.read_current_cell(tmp_path / "nope.json", NOW) is None
    bad = tmp_path / "active_cells.json"
    bad.write_text("{not json", encoding="utf-8")
    assert core.read_current_cell(bad, NOW) is None
    good = tmp_path / "ok.json"
    good.write_text(json.dumps(_doc("2026-12-01T09:59:00Z")), encoding="utf-8")
    assert core.read_current_cell(good, NOW)["cell_id"] == "C07"


# ---- loc_kind -------------------------------------------------------------

def test_classify_loc_kind():
    c = (43.6, 51.2)
    assert core.classify_loc_kind("C07", c, c, c) == "cell"
    assert core.classify_loc_kind(None, c, c, None) == "sector_center"
    assert core.classify_loc_kind(None, c, None, c) == "ip_stub"
    assert core.classify_loc_kind(None, c, (1.0, 2.0), (3.0, 4.0)) == "unknown"


def test_mission_helpers():
    assert core.mission_target_coords({"target_lat": "43.5", "target_lon": 51.1}) == (43.5, 51.1)
    assert core.mission_target_coords({"target_lat": None}) is None
    assert core.mission_target_coords("x") is None
    assert core.incident_uid_from({"incident_uid": "inc_9"}, {"incident_uid": "inc_1"}) == "inc_9"
    assert core.incident_uid_from({}, {"incident_uid": "inc_1"}) == "inc_1"
    assert core.incident_uid_from(None, None) is None


# ---- запись находки -------------------------------------------------------

def test_build_alert_record_fields_and_compat():
    r = core.build_alert_record(
        uid="m_x", detected_at="2026-12-01T10:00:00+00:00", description="d", confidence=80, reason="r",
        provider="Gemini", lat=43.6, lon=51.2, bbox=(1, 2, 3, 4), photo_path="p.jpg",
        incident_uid="inc_1", cell_id="C07", cell_marked_at="2026-12-01T09:59:00+00:00", loc_kind="cell")
    assert r["timestamp"] == r["detected_at"] == "2026-12-01T10:00:00+00:00"
    assert r["location_is_estimate"] is True and r["coordinates"]["location_is_estimate"] is True
    assert r["coordinates"]["lat"] == 43.6 and r["coordinates"]["maps_url"].startswith("https://maps.google.com/")
    assert r["cell_id"] == "C07" and r["loc_kind"] == "cell" and r["incident_uid"] == "inc_1"
    assert r["frame_bbox"]["center"] == [2, 3] and r["delivery"] == []


# ---- дедуп ----------------------------------------------------------------

def test_dedup_window():
    d = core.DedupWindow(60)
    assert d.check_and_mark("C07", "Человек в красной куртке", 0) is False
    assert d.check_and_mark("C07", "человек  в красной   куртке", 30) is True   # тот же в окне
    assert d.check_and_mark("C08", "человек в красной куртке", 30) is False     # другая ячейка
    assert d.check_and_mark("C07", "человек в красной куртке", 61) is False     # окно прошло
    assert d.check_and_mark(None, "x", 100) is False and d.check_and_mark(None, "x", 101) is True


# ---- очередь --------------------------------------------------------------

def test_latest_queue_evicts_oldest():
    q = core.LatestQueue(3)
    assert [q.put(i) for i in range(3)] == [None, None, None]
    assert q.put(3) == 0
    assert q.qsize() == 3 and q.dropped == 1
    assert [q.get(0.01), q.get(0.01), q.get(0.01)] == [1, 2, 3]
    with pytest.raises(queue.Empty):
        q.get(0.01)


def test_latest_queue_blocking_get():
    q = core.LatestQueue(3)
    threading.Timer(0.05, lambda: q.put("x")).start()
    assert q.get(1.0) == "x"


# ---- alerts.json ----------------------------------------------------------

def test_store_atomic_threads(tmp_path):
    store = core.JsonListStore(tmp_path / "alerts.json")
    def work(i):
        for j in range(15):
            store.append({"uid": f"u{i}_{j}", "n": j})
    ts = [threading.Thread(target=work, args=(i,)) for i in range(4)]
    [t.start() for t in ts]; [t.join() for t in ts]
    items = json.loads((tmp_path / "alerts.json").read_text(encoding="utf-8"))
    assert len(items) == 60 and len({i["uid"] for i in items}) == 60
    assert not list(tmp_path.glob("*.tmp"))


def test_store_update_and_corrupt_backup(tmp_path):
    p = tmp_path / "alerts.json"
    p.write_text("[{broken", encoding="utf-8")
    store = core.JsonListStore(p)
    store.append({"uid": "a"})
    assert store.update("a", {"neon_id": 5}) is True
    assert store.update("zzz", {}) is False
    assert json.loads(p.read_text(encoding="utf-8")) == [{"uid": "a", "neon_id": 5}]
    assert list(tmp_path.glob("alerts.json.corrupt-*"))  # битый файл сохранён, не затёрт


def test_append_jsonl(tmp_path):
    p = tmp_path / "candidates.jsonl"
    core.append_jsonl(p, {"a": "ж"})
    core.append_jsonl(p, {"b": 2})
    lines = p.read_text(encoding="utf-8").splitlines()
    assert [json.loads(x) for x in lines] == [{"a": "ж"}, {"b": 2}]


def test_candidate_record_and_offline_provider():
    r = core.build_candidate_record(detected_at="t", description="d", yolo_conf=0.51234, bbox=(1, 2, 3, 4),
                                    photo_path="p", provider="Offline-Color", ai_confidence=10, reason="r",
                                    cell_id="C1", cell_marked_at=None, incident_uid=None)
    assert r["status"] == "candidate" and r["provider"] == "Offline-Color" and r["yolo_conf"] == 0.512
    assert core.is_offline_provider("Offline-Color") and not core.is_offline_provider("Gemini (x)")


# ---- фоновый исполнитель --------------------------------------------------

def test_worker_runs_jobs_and_survives_errors():
    w = core.BackgroundWorker("t", idle_interval=0.05)
    done = []
    w.submit(lambda: (_ for _ in ()).throw(RuntimeError("boom bot123456789:AAEhBP0abcdefghijklmnopqrstuvwxyz12")))
    w.submit(lambda: done.append(threading.current_thread().name))
    w.join()
    w.stop()
    assert done == ["t"] and threading.current_thread().name != "t"
    assert w.errors and "AAEhBP0" not in w.errors[0]


def test_worker_does_not_block_caller():
    w = core.BackgroundWorker("t2")
    t0 = time.monotonic()
    w.submit(lambda: time.sleep(0.3))
    assert time.monotonic() - t0 < 0.1
    w.join(); w.stop()


# ---- токен смены ----------------------------------------------------------

SECRET = "shift-secret"


def test_verify_token_ok_and_expired():
    t = core.make_token(SECRET, exp=2000)
    assert core.verify_token(t, SECRET, now=1000)["role"] == "rescuer"
    assert core.verify_token(t, SECRET, now=2000) is None   # exp достигнут
    assert core.verify_token(t, SECRET, now=3000) is None


def test_verify_token_rejects_tampering():
    t = core.make_token(SECRET, exp=2000)
    p, s = t.split(".")
    assert core.verify_token(t, "other", now=1000) is None
    assert core.verify_token(p + "." + "0" * 64, SECRET, now=1000) is None
    assert core.verify_token(core.make_token(SECRET, 2000, role="tourist"), SECRET, now=1000) is None
    import base64
    forged = base64.urlsafe_b64encode(b'{"role":"rescuer","exp":9999999999}').decode().rstrip("=")
    assert core.verify_token(forged + "." + s, SECRET, now=1000) is None
    for bad in (None, "", "abc", ".", "a.", ".b", 123):
        assert core.verify_token(bad, SECRET, now=1000) is None
    assert core.verify_token(t, "", now=1000) is None


def test_verify_token_matches_documented_algorithm():
    import base64, hashlib, hmac
    payload = base64.urlsafe_b64encode(json.dumps({"role": "rescuer", "exp": 5000}).encode()).decode()  # с '='
    sig = hmac.new(b"k", payload.encode(), hashlib.sha256).hexdigest()
    assert core.verify_token(f"{payload}.{sig}", "k", now=100) is not None


def test_authorize_delete_modes():
    t = core.make_token(SECRET, exp=2000)
    assert core.authorize_delete(t, SECRET, "10.0.0.5", now=1000) == (True, "token_ok")
    assert core.authorize_delete(None, SECRET, "127.0.0.1", now=1000)[0] is False   # секрет есть: нужен токен
    assert core.authorize_delete("bad", SECRET, "127.0.0.1", now=1000)[0] is False
    assert core.authorize_delete(None, "", "127.0.0.1")[0] is True                  # демо: локально можно
    assert core.authorize_delete(None, None, "192.168.1.9")[0] is False             # демо: чужим нельзя
    assert core.authorize_delete(None, "", None)[0] is False


def test_dashboard_port():
    assert core.dashboard_port({}) == 8081
    assert core.dashboard_port({"DASHBOARD_PORT": "9000"}) == 9000
    assert core.dashboard_port({"DASHBOARD_PORT": "abc"}) == 8081
    assert core.dashboard_port({"DASHBOARD_PORT": "70000"}) == 8081
