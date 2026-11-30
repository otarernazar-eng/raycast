"""DELETE в дашборде: без psycopg2 (подменяем модуль) и без БД."""
import sys
import types

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

import core


@pytest.fixture
def client(monkeypatch):
    for name in ("psycopg2", "psycopg2.extras"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    sys.modules["psycopg2.extras"].RealDictCursor = object
    sys.modules["psycopg2"].extras = sys.modules["psycopg2.extras"]
    sys.modules.pop("dashboard", None)
    import dashboard
    import db

    class Cur:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, *a): pass
        def fetchone(self): return (7,)
    class Conn:
        def cursor(self): return Cur()
        def commit(self): pass
        def close(self): pass
    monkeypatch.setattr(db, "connect", lambda url=None: Conn())
    monkeypatch.setattr(dashboard.db, "connect", lambda url=None: Conn())
    monkeypatch.setattr(dashboard, "ensure_schema", lambda c: None)
    from fastapi.testclient import TestClient
    yield lambda host: TestClient(dashboard.app, client=(host, 5000))
    sys.modules.pop("dashboard", None)


def test_demo_mode_local_only(client, monkeypatch):
    monkeypatch.delenv("SAFETRIP_SHIFT_SECRET", raising=False)
    assert client("127.0.0.1").delete("/api/incidents/7").status_code == 200
    assert client("192.168.0.20").delete("/api/incidents/7").status_code == 403


def test_secret_mode_requires_valid_token(client, monkeypatch):
    import time
    monkeypatch.setenv("SAFETRIP_SHIFT_SECRET", "s3")
    c = client("127.0.0.1")
    assert c.delete("/api/incidents/7").status_code == 401
    good = core.make_token("s3", time.time() + 60)
    assert c.delete("/api/incidents/7", headers={"X-Shift-Token": good}).status_code == 200
    old = core.make_token("s3", time.time() - 1)
    assert c.delete("/api/incidents/7", headers={"X-Shift-Token": old}).status_code == 401


def test_dashboard_redacts_db_error_and_escapes_html(client, monkeypatch):
    import dashboard

    monkeypatch.setenv("DATABASE_URL", "postgresql://user:SuperSecretPass123@ep-host/neondb")
    monkeypatch.setattr(
        dashboard,
        "fetch_incidents",
        lambda limit=100: (_ for _ in ()).throw(RuntimeError("failed connecting to postgresql://user:SuperSecretPass123@ep-host/neondb")),
    )
    c = client("127.0.0.1")
    r = c.get("/api/incidents")
    assert r.status_code == 500
    assert "SuperSecretPass123" not in r.text
    assert "***" in r.text
    html = c.get("/").text
    assert "esc(item.description" in html
    assert "esc(item.reason" in html
