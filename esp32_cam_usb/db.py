from __future__ import annotations

import base64
import os
from pathlib import Path
from typing import Any, Optional, Tuple

import psycopg2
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
"""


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
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
    conn.commit()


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
) -> int:
    """Insert a matched person detection (with photo & geolocation) into Neon Postgres."""
    url = get_database_url()
    photo_b64: Optional[str] = None
    if photo_path is not None and photo_path.exists():
        photo_b64 = base64.b64encode(photo_path.read_bytes()).decode("ascii")

    x1, y1, x2, y2 = bbox
    conn = psycopg2.connect(url)
    try:
        ensure_schema(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO person_matches (
                    detected_at, description, confidence, reason, provider,
                    lat, lon, maps_url, bbox_x1, bbox_y1, bbox_x2, bbox_y2,
                    photo_path, photo_mime, photo_base64
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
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
                ),
            )
            row_id = int(cur.fetchone()[0])
        conn.commit()
        return row_id
    finally:
        conn.close()
