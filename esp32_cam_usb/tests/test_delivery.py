"""Notifier и db без сети и без psycopg2: подменяем Neon и requests."""
import json
import sys
import types

import pytest

import core
import db


@pytest.fixture
def notifier(tmp_path, monkeypatch):
    import notifier as n
    monkeypatch.setattr(n, "_store", core.JsonListStore(tmp_path / "alerts.json"))
    monkeypatch.setattr(n, "play_alert_sound", lambda: None)
    monkeypatch.setattr(n, "_worker", None)
    n._pending_neon.clear()
    yield n
    if n._worker:
        n._worker.stop()


def _send(n, tmp_path, **kw):
    photo = tmp_path / "m.jpg"
    photo.write_bytes(b"\xff\xd8x")
    done = []
    rec = n.send_match_alert(description="d", confidence=90, reason="r", provider="Gemini", lat=43.6, lon=51.2,
                             bbox=(1, 2, 3, 4), photo_path=photo, on_done=done.append, **kw)
    n._get_worker().join()
    return rec, done, n._store.read_all()


def test_alert_written_immediately_then_delivery_in_background(notifier, tmp_path, monkeypatch):
    seen = {}
    def fake_neon(**kw):
        seen.update(kw)
        return 77
    monkeypatch.setattr(db, "save_match_to_neon", fake_neon)
    rec, done, items = _send(notifier, tmp_path, uid="m_20261201100000_ab12", incident_uid="inc_1",
                             cell_id="C07", cell_marked_at="2026-12-01T09:59:00+00:00", loc_kind="cell",
                             telegram_token="", telegram_chat_id="", webhook_url="")
    assert rec["delivery"][:2] == ["alerts.json", "queued"]
    assert items[0]["uid"] == "m_20261201100000_ab12" and items[0]["neon_id"] == 77
    assert "neon_db:ok(id=77)" in items[0]["delivery"] and "queued" not in items[0]["delivery"]
    assert seen["uid"] == "m_20261201100000_ab12" and seen["cell_id"] == "C07" and seen["loc_kind"] == "cell"
    assert seen["detected_at"].endswith("+00:00")
    assert done and done[0]["neon_id"] == 77


def test_neon_failure_does_not_leak_secrets_and_is_retried(notifier, tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:topsecretpw@h/db")
    calls = {"n": 0}
    def flaky(**kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("could not connect to postgresql://u:topsecretpw@h/db timeout")
        return 5
    monkeypatch.setattr(db, "save_match_to_neon", flaky)
    rec, done, items = _send(notifier, tmp_path, telegram_token="", telegram_chat_id="", webhook_url="")
    text = json.dumps(items)
    assert "topsecretpw" not in text and "neon_db:err" in text
    assert len(notifier._pending_neon) == 1
    notifier._flush_pending_neon()   # связь появилась: повтор
    items = notifier._store.read_all()
    assert items[0]["neon_id"] == 5 and not notifier._pending_neon
    assert any("retry" in d for d in items[0]["delivery"])


def test_telegram_error_is_redacted(notifier, tmp_path, monkeypatch):
    token = "123456789:AAEhBP0abcdefghijklmnopqrstuvwxyz12"
    monkeypatch.setattr(db, "save_match_to_neon", lambda **kw: 1)
    import requests
    def boom(url, **kw):
        raise requests.ConnectionError(f"Max retries with url: {url}")
    monkeypatch.setattr(notifier.requests, "post", boom)
    rec, done, items = _send(notifier, tmp_path, telegram_token=token, telegram_chat_id="42", webhook_url="")
    text = json.dumps(items) + json.dumps(done, default=str)
    assert token not in text and "AAEhBP0" not in text
    assert any(d.startswith("telegram:err(") for d in items[0]["delivery"])


def test_slow_network_does_not_block_caller(notifier, tmp_path, monkeypatch):
    import time
    monkeypatch.setattr(db, "save_match_to_neon", lambda **kw: time.sleep(0.4) or 1)
    photo = tmp_path / "m.jpg"; photo.write_bytes(b"x")
    t0 = time.monotonic()
    notifier.send_match_alert(description="d", confidence=1, reason="r", provider="p", lat=1, lon=2,
                              bbox=(0, 0, 1, 1), photo_path=photo, telegram_token="", telegram_chat_id="", webhook_url="")
    assert time.monotonic() - t0 < 0.2
    notifier._get_worker().join()


# ---- db.py ----------------------------------------------------------------

def test_schema_has_new_columns_and_unique_index():
    sql = db.SCHEMA_SQL
    for frag in ("ADD COLUMN IF NOT EXISTS uid TEXT", "incident_uid TEXT", "cell_id TEXT", "loc_kind TEXT",
                 "cell_marked_at TIMESTAMPTZ", "CREATE UNIQUE INDEX IF NOT EXISTS person_matches_uid_ux"):
        assert frag in sql


class _Cur:
    def __init__(self, log, fetch): self.log, self.fetch = log, fetch
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, sql, params=None): self.log.append((" ".join(sql.split()), params))
    def fetchone(self): return self.fetch.pop(0) if self.fetch else None


class _Conn:
    def __init__(self, log, fetch): self.log, self.fetch, self.closed = log, fetch, False
    def cursor(self): return _Cur(self.log, self.fetch)
    def commit(self): pass
    def close(self): self.closed = True


def _fake_psycopg2(monkeypatch, fetch):
    log, kwargs = [], {}
    mod = types.ModuleType("psycopg2")
    def connect(url, **kw):
        kwargs.update(kw); return _Conn(log, fetch)
    mod.connect = connect
    monkeypatch.setitem(sys.modules, "psycopg2", mod)
    monkeypatch.setattr(db, "get_database_url", lambda: "postgresql://x")
    monkeypatch.setattr(db, "_schema_ok", False)
    return log, kwargs


def test_connect_timeout_and_statement_timeout(monkeypatch, tmp_path):
    log, kwargs = _fake_psycopg2(monkeypatch, [(11,)])
    rid = db.save_match_to_neon(detected_at="2026-12-01T10:00:00+00:00", description="d", confidence=1, reason="r",
                                provider="p", lat=1.0, lon=2.0, maps_url="u", bbox=(1, 2, 3, 4), uid="m_1")
    assert rid == 11 and kwargs["connect_timeout"] == 5
    sqls = [s for s, _ in log]
    assert any("SET LOCAL statement_timeout = 5000" in s for s in sqls)
    ins = next(s for s, _ in log if s.startswith("INSERT INTO person_matches"))
    assert "ON CONFLICT (uid) WHERE uid IS NOT NULL DO NOTHING" in ins


def test_conflict_returns_existing_id(monkeypatch):
    log, _ = _fake_psycopg2(monkeypatch, [None, (42,)])   # INSERT ничего не вернул -> SELECT по uid
    rid = db.save_match_to_neon(detected_at="t", description="d", confidence=1, reason="r", provider="p",
                                lat=1.0, lon=2.0, maps_url="u", bbox=(1, 2, 3, 4), uid="m_dup")
    assert rid == 42
    assert any(s.startswith("SELECT id FROM person_matches WHERE uid") for s, _ in log)
