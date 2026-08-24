"""Seed/đổi account đăng nhập — hash mật khẩu (PBKDF2) rồi upsert vào `users`.

Mặc định seed account: sale-agents / sample@123.
Tùy chỉnh qua env: SEED_USERNAME, SEED_PASSWORD, SEED_DISPLAY_NAME, SEED_ROLE.

Usage:
    cd backend && uv run python scripts/seed_admin_user.py
"""

from __future__ import annotations

import os
import pathlib
import sys

import psycopg

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.core.security import hash_password  # noqa: E402

_UPSERT = """
INSERT INTO users (username, password_hash, display_name, role)
VALUES (%(username)s, %(password_hash)s, %(display_name)s, %(role)s)
ON CONFLICT (username) DO UPDATE SET
    password_hash = EXCLUDED.password_hash,
    display_name  = EXCLUDED.display_name,
    role          = EXCLUDED.role,
    is_active     = TRUE
"""


def _dsn() -> str:
    url = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_revenue")
    return url.replace("+asyncpg", "")


def main() -> int:
    username = os.getenv("SEED_USERNAME", "sale-agents")
    password = os.getenv("SEED_PASSWORD", "sample@123")
    params = {
        "username": username,
        "password_hash": hash_password(password),
        "display_name": os.getenv("SEED_DISPLAY_NAME", "Sales Agent"),
        "role": os.getenv("SEED_ROLE", "sales_agent"),
    }
    with psycopg.connect(_dsn()) as conn, conn.cursor() as cur:
        cur.execute(_UPSERT, params)
        conn.commit()
    print(f"Seeded user '{username}'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
