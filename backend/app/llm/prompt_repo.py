"""Prompt repository — load prompt content (current version) từ `prompts`.

[03-agent-prompts § Lưu trữ & versioning]. Cache 5 phút (Knowledge Base có thể
override version qua /knowledge/prompts). Fallback empty string nếu thiếu key.
"""

from __future__ import annotations

import time

from sqlalchemy import text

from app.core.database import engine

_CACHE_TTL = 300  # 5 phút
_cache: dict[str, tuple[float, str]] = {}


async def get_prompt(prompt_key: str) -> str:
    """Trả content của version is_current. Cache 5'."""
    now = time.monotonic()
    cached = _cache.get(prompt_key)
    if cached and now - cached[0] < _CACHE_TTL:
        return cached[1]

    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    """
                    SELECT content FROM prompt_versions
                    WHERE prompt_key = :k AND is_current = TRUE
                    LIMIT 1
                    """
                ),
                {"k": prompt_key},
            )
        ).first()
    content = row[0] if row else ""
    _cache[prompt_key] = (now, content)
    return content


async def get_prompt_or_fallback(prompt_key: str, fallback: str) -> str:
    """Load Prompt Master; dùng `fallback` khi DB rỗng hoặc thiếu key."""
    content = (await get_prompt(prompt_key)).strip()
    return content or fallback


def invalidate(prompt_key: str | None = None) -> None:
    """Xóa cache (gọi khi Knowledge Base cập nhật prompt)."""
    if prompt_key:
        _cache.pop(prompt_key, None)
    else:
        _cache.clear()
