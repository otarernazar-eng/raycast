"""Shift token (HMAC, stdlib only), shift code check and a tiny in-memory rate limiter.

Token format:  base64url(payload_json) + "." + hex(hmac_sha256(secret, payload_b64))
payload:       {"role": "rescuer", "exp": <unix ts>, "name": <str>}      lifetime: 12 h

Everything is switchable via environment (read at call time, so tests can flip it):
  SAFETRIP_AUTH=0            -> middleware lets everything through (tests / debugging)
  SAFETRIP_SHIFT_CODE=...    -> shift code (default "1120" = demo mode)
  SAFETRIP_SHIFT_SECRET=...  -> HMAC secret; otherwise a random one is generated once and
                                kept in data/local/.shift_secret so tokens survive a restart
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, Optional, Tuple

from safetrip.kb import DATA_DIR

TOKEN_TTL_S = 12 * 3600
TOKEN_HEADER = "X-Shift-Token"
DEFAULT_SHIFT_CODE = "1120"
# Old demo codes keep working ONLY while the default demo code is in use.
LEGACY_DEMO_CODES = ("112", "admin")
SECRET_FILE = DATA_DIR / "local" / ".shift_secret"

_SECRET_CACHE: Optional[bytes] = None
_SECRET_LOCK = threading.Lock()


# --------------------------------------------------------------------------- config
def auth_enabled() -> bool:
    return os.environ.get("SAFETRIP_AUTH", "1").strip() != "0"


def shift_code() -> str:
    return os.environ.get("SAFETRIP_SHIFT_CODE", "").strip() or DEFAULT_SHIFT_CODE


def is_demo() -> bool:
    """True while the built-in demo code is in use (SAFETRIP_SHIFT_CODE not set)."""
    return not os.environ.get("SAFETRIP_SHIFT_CODE", "").strip()


def check_code(code: str) -> bool:
    code = (code or "").strip()
    ok = hmac.compare_digest(code.encode("utf-8"), shift_code().encode("utf-8"))
    if not ok and is_demo():
        for legacy in LEGACY_DEMO_CODES:
            if hmac.compare_digest(code.encode("utf-8"), legacy.encode("utf-8")):
                ok = True
    return ok


# --------------------------------------------------------------------------- secret
def get_secret() -> bytes:
    global _SECRET_CACHE
    env = os.environ.get("SAFETRIP_SHIFT_SECRET", "").strip()
    if env:
        return env.encode("utf-8")
    with _SECRET_LOCK:
        if _SECRET_CACHE is not None:
            return _SECRET_CACHE
        try:
            if SECRET_FILE.exists():
                val = SECRET_FILE.read_text(encoding="utf-8").strip()
                if len(val) >= 32:
                    _SECRET_CACHE = val.encode("utf-8")
                    return _SECRET_CACHE
        except OSError:
            pass
        val = secrets.token_hex(32)
        try:
            SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = SECRET_FILE.with_name(f".shift_secret.{os.getpid()}.tmp")
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(val)
            os.replace(tmp, SECRET_FILE)
        except OSError:
            pass  # in-memory only: tokens will not survive a restart
        _SECRET_CACHE = val.encode("utf-8")
        return _SECRET_CACHE


# --------------------------------------------------------------------------- token
def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _sign(payload_b64: str, secret: bytes) -> str:
    return hmac.new(secret, payload_b64.encode("ascii"), hashlib.sha256).hexdigest()


def issue_token(
    name: str = "",
    *,
    now: Optional[float] = None,
    ttl: int = TOKEN_TTL_S,
    secret: Optional[bytes] = None,
) -> Tuple[str, int]:
    """Return (token, exp). `now`/`secret` are injectable for tests."""
    t = time.time() if now is None else now
    exp = int(t) + int(ttl)
    payload = {"role": "rescuer", "exp": exp, "name": (name or "")[:80]}
    p64 = _b64e(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    return f"{p64}.{_sign(p64, secret if secret is not None else get_secret())}", exp


def verify_token(
    token: Optional[str],
    *,
    now: Optional[float] = None,
    secret: Optional[bytes] = None,
) -> Optional[Dict[str, Any]]:
    """Return the payload if the token is genuine, unexpired and role == rescuer, else None."""
    if not token or not isinstance(token, str) or token.count(".") != 1 or len(token) > 2048:
        return None
    p64, sig = token.split(".", 1)
    try:
        expected = _sign(p64, secret if secret is not None else get_secret())
        if not hmac.compare_digest(sig.strip().lower().encode("ascii"), expected.encode("ascii")):
            return None
        payload = json.loads(_b64d(p64).decode("utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict) or payload.get("role") != "rescuer":
        return None
    try:
        exp = float(payload["exp"])
    except Exception:
        return None
    if (time.time() if now is None else now) > exp:
        return None
    return payload


# --------------------------------------------------------------------------- which paths need a token
def is_protected(method: str, path: str) -> bool:
    """Paths that need X-Shift-Token.

    Protected:  /api/rescue/*, /api/drone/*, GET /api/incidents (list), PATCH /api/incidents/{uid},
                anything under /api/incidents/{uid}/... (cells).
    Open:       POST /api/incidents, GET /api/incidents/{uid} (tourist polls own status),
                /api/sos/send, /api/meta, OPTIONS, everything else.
    """
    method = method.upper()
    if method == "OPTIONS":
        return False
    p = path.rstrip("/") or "/"
    if p == "/api/rescue" or p.startswith("/api/rescue/"):
        return True
    if p == "/api/drone" or p.startswith("/api/drone/"):
        return True
    if p == "/api/incidents":
        return method != "POST"
    if p.startswith("/api/incidents/"):
        rest = p[len("/api/incidents/"):]
        if "/" in rest:          # /{uid}/cells and any future sub-resource
            return True
        return method not in ("GET", "HEAD")   # GET one = open; PATCH/DELETE/PUT = shift only
    return False


# --------------------------------------------------------------------------- rate limiter
class RateLimiter:
    """Sliding-window counter per key, memory only (single process is enough here)."""

    def __init__(self) -> None:
        self._hits: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, q: Deque[float], now: float, window: float) -> None:
        while q and now - q[0] >= window:
            q.popleft()

    def hit(self, key: str, limit: int, window: float = 60.0, now: Optional[float] = None) -> bool:
        """Record a hit; True if still within `limit` per `window` seconds."""
        t = time.monotonic() if now is None else now
        with self._lock:
            if len(self._hits) > 5000:
                for k in [k for k, q in self._hits.items() if not q or t - q[-1] >= window]:
                    self._hits.pop(k, None)
            q = self._hits.setdefault(key, deque())
            self._prune(q, t, window)
            if len(q) >= limit:
                return False
            q.append(t)
            return True

    def count(self, key: str, window: float = 60.0, now: Optional[float] = None) -> int:
        t = time.monotonic() if now is None else now
        with self._lock:
            q = self._hits.get(key)
            if not q:
                return 0
            self._prune(q, t, window)
            return len(q)

    def add(self, key: str, now: Optional[float] = None) -> None:
        t = time.monotonic() if now is None else now
        with self._lock:
            self._hits.setdefault(key, deque()).append(t)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


RATE = RateLimiter()
SOS_PER_MIN = 10          # POST /api/sos/send per IP
INCIDENT_POST_PER_MIN = 30
LOGIN_FAILS_PER_MIN = 5
