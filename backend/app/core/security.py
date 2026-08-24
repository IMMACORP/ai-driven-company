"""Auth tối giản — hash mật khẩu (PBKDF2 stdlib) + session cookie ký HMAC.

Chọn stdlib (hashlib/hmac/secrets) để KHÔNG thêm dependency → không phải rebuild
image. Đủ cho login nội bộ (1 account seeder sale-agents). Nếu về sau cần
mạnh hơn có thể đổi sang bcrypt/argon2 + JWT.

- `hash_password` / `verify_password`: định dạng `pbkdf2_sha256$<iters>$<salt_hex>$<hash_hex>`.
- `sign_session` / `verify_session`: token `<payload_b64>.<hmac_b64>`, payload JSON
  {uid, un, exp}. Cookie httpOnly do backend set; middleware FE chỉ cần thấy cookie.
- `require_user`: FastAPI dependency đọc cookie → dict user, else 401.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from fastapi import HTTPException, Request

from app.core.config import settings

SESSION_COOKIE = "ai_session"
_PBKDF2_ITERATIONS = 200_000
# Fallback secret cho demo khi chưa đặt AUTH_SECRET (đủ chạy ngay; prod nên set env).
_DEFAULT_SECRET = "ai-revenue-squad-demo-secret-change-me"


def _secret() -> bytes:
    return (settings.auth_secret or _DEFAULT_SECRET).encode("utf-8")


# ── Password ──
def hash_password(password: str, *, iterations: int = _PBKDF2_ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters_s, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iters_s))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(dk.hex(), hash_hex)


# ── Session token (HMAC-signed) ──
def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign_session(user_id: str, username: str) -> str:
    ttl = max(1, int(settings.session_ttl_hours)) * 3600
    payload = {"uid": user_id, "un": username, "exp": int(time.time()) + ttl}
    body = _b64e(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64e(hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{sig}"


def verify_session(token: str | None) -> dict[str, Any] | None:
    if not token or "." not in token:
        return None
    body, _, sig = token.partition(".")
    expected = _b64e(hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        payload = json.loads(_b64d(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    return payload


def session_max_age() -> int:
    return max(1, int(settings.session_ttl_hours)) * 3600


# ── FastAPI dependency ──
async def require_user(request: Request) -> dict[str, Any]:
    """Guard cho /api/v1 (trừ /auth). Đọc session cookie → payload user, else 401."""
    payload = verify_session(request.cookies.get(SESSION_COOKIE))
    if not payload:
        raise HTTPException(401, detail={"error": {"code": "UNAUTHENTICATED", "message": "Cần đăng nhập"}})
    return payload
