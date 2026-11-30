from __future__ import annotations

import base64
import os
from pathlib import Path
import threading
from typing import Any, Optional, Tuple

from dotenv import load_dotenv

BASE_DIR = Path(__file__).parent
ROOT_DIR = BASE_DIR.parent

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS person_matches (
    id BIGSERIAL PRIMARY KEY,
    detected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    description TEXT NOT NULL,
    confidence INTEGER NOT NULL,
    reason TEXT,
    provider TEXT,
    lat DOUBLE PRECISION NOT NULL,
    lon DOUBLE PRECISION NOT NULL,
    maps_url TEXT NOT NULL,
    bbox_x1 INTEGER,
    bbox_y1 INTEGER,
    bbox_x2 INTEGER,
    bbox_y2 INTEGER,
    photo_path TEXT,
    photo_mime TEXT NOT NULL DEFAULT 'image/jpeg',
    photo_base64 TEXT
);
ALTER TABLE person_matches
    ADD COLUMN IF NOT EXISTS uid TEXT,
    ADD COLUMN IF NOT EXISTS incident_uid TEXT,
    ADD COLUMN IF NOT EXISTS cell_id TEXT,
    ADD COLUMN IF NOT EXISTS loc_kind TEXT,
    ADD COLUMN IF NOT EXISTS cell_marked_at TIMESTAMPTZ;
CREATE UNIQUE INDEX IF NOT EXISTS person_matches_uid_ux ON person_matches (uid) WHERE uid IS NOT NULL;
"""

CONNECT_TIMEOUT_S = 5
STATEMENT_TIMEOUT_MS = 5000

_schema_ok = False
_schema_lock = threading.Lock()


def connect(url: Optional[str] = None) -> Any:
    """Подключение к Neon с таймаутами: «чёрная дыра» в сети не вешает поток навсегда."""
    import psycopg2  # импорт здесь: чистая логика и тесты не требуют psycopg2

    conn = psycopg2.connect(
        url or get_database_url(),
        connect_timeout=int(os.getenv("DB_CONNECT_TIMEOUT", CONNECT_TIMEOUT_S)),
    )
    return conn


def apply_statement_timeout(conn: Any) -> None:
    """SET LOCAL внутри текущей транзакции: работает и через пулер Neon (pgbouncer, transaction mode),
    где SET уровня сессии и options=-c в стартовом пакете не гарантированы."""
    ms = int(os.getenv("DB_STATEMENT_TIMEOUT_MS", STATEMENT_TIMEOUT_MS))
    with conn.cursor() as cur:
        cur.execute(f"SET LOCAL statement_timeout = {ms}")


def get_database_url() -> str:
    # Load project root .env.local (created by `neon deploy`) and local .env
    load_dotenv(ROOT_DIR / ".env.local", override=False)
    load_dotenv(ROOT_DIR / ".env", override=False)
    load_dotenv(BASE_DIR / ".env", override=False)
    url = (os.getenv("DATABASE_URL") or os.getenv("DATABASE_URL_UNPOOLED") or "").strip()
    if not url:
        raise RuntimeError("DATABASE_URL not found in .env.local or environment")
    return url


def ensure_schema(conn: Any) -> None:
    """DDL выполняется один раз за процесс (раньше - при каждой записи/опросе)."""
    global _schema_ok
    if _schema_ok:
        return
    with _schema_lock:
        if _schema_ok:
            return
        apply_statement_timeout(conn)
        with conn.cursor() as cur:
            cur.execute(SCHEMA_SQL)
        conn.commit()
        _schema_ok = True


def save_match_to_neon(
    *,
    detected_at: str,
    description: str,
    confidence: int,
    reason: str,
    provider: str,
    lat: float,
    lon: float,
    maps_url: str,
    bbox: Tuple[int, int, int, int],
    photo_path: Optional[Path] = None,
    uid: Optional[str] = None,
    incident_uid: Optional[str] = None,
    cell_id: Optional[str] = None,
    loc_kind: Optional[str] = None,
    cell_marked_at: Optional[str] = None,
) -> int:
    """Insert a matched person detection into Neon Postgres. Idempotent by uid (ON CONFLICT DO NOTHING).

    detected_at / cell_marked_at: ISO 8601 with explicit UTC offset.
    """
    url = get_database_url()
    photo_b64: Optional[str] = None
    if photo_path is not None and photo_path.exists():
        photo_b64 = base64.b64encode(photo_path.read_bytes()).decode("ascii")

    x1, y1, x2, y2 = bbox
    conn = connect(url)
    try:
        ensure_schema(conn)
        apply_statement_timeout(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO person_matches (
                    detected_at, description, confidence, reason, provider,
                    lat, lon, maps_url, bbox_x1, bbox_y1, bbox_x2, bbox_y2,
                    photo_path, photo_mime, photo_base64,
                    uid, incident_uid, cell_id, loc_kind, cell_marked_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s)
                ON CONFLICT (uid) WHERE uid IS NOT NULL DO NOTHING
                RETURNING id;
                """,
                (
                    detected_at,
                    description,
                    int(confidence),
                    reason,
                    provider,
                    float(lat),
                    float(lon),
                    maps_url,
                    int(x1),
                    int(y1),
                    int(x2),
                    int(y2),
                    str(photo_path) if photo_path else None,
                    "image/jpeg",
                    photo_b64,
                    uid,
                    incident_uid,
                    cell_id,
                    loc_kind,
                    cell_marked_at,
                ),
            )
            row = cur.fetchone()
            if row is None and uid:  # повтор той же находки: берём существующую строку
                cur.execute("SELECT id FROM person_matches WHERE uid = %s;", (uid,))
                row = cur.fetchone()
            row_id = int(row[0])
        conn.commit()
        return row_id
    finally:
        conn.close()
