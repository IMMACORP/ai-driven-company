"""Runtime toggles — persist DB + in-memory cache.

UI Agent Console điều khiển adaptive thinking (chỉ model `assistant`);
fallback `settings.bedrock_adaptive_thinking`.
"""

from __future__ import annotations

import json
import logging

from sqlalchemy import text

from app.core.config import settings
from app.core.database import engine

logger = logging.getLogger("ai_revenue.runtime")

_KEY_ADAPTIVE_THINKING = "adaptive_thinking"
_override_adaptive_thinking: bool | None = None


def _parse_json_value(raw: object) -> dict | None:
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def adaptive_thinking_enabled() -> bool:
    """Sync read — ưu tiên cache in-process (tests + sau khi PUT)."""
    if _override_adaptive_thinking is not None:
        return _override_adaptive_thinking
    return settings.bedrock_adaptive_thinking


async def fetch_adaptive_thinking_enabled() -> bool:
    """Đọc DB mỗi lần invoke — đồng bộ sau uvicorn reload / multi-worker."""
    global _override_adaptive_thinking
    try:
        async with engine.connect() as conn:
            row = (
                await conn.execute(
                    text("SELECT value FROM app_runtime_settings WHERE key = :k"),
                    {"k": _KEY_ADAPTIVE_THINKING},
                )
            ).mappings().first()
        parsed = _parse_json_value(row["value"]) if row else None
        if parsed is not None and "enabled" in parsed:
            enabled = bool(parsed["enabled"])
            _override_adaptive_thinking = enabled
            return enabled
    except Exception as exc:  # noqa: BLE001
        logger.debug("adaptive_thinking DB read skipped: %s", exc)
    return adaptive_thinking_enabled()


async def load_runtime_settings() -> None:
    """Đọc override từ DB lúc startup."""
    enabled = await fetch_adaptive_thinking_enabled()
    logger.info("adaptive_thinking startup: %s", enabled)


async def set_adaptive_thinking(enabled: bool) -> bool:
    global _override_adaptive_thinking
    _override_adaptive_thinking = enabled
    payload = json.dumps({"enabled": enabled})
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    """
                    INSERT INTO app_runtime_settings (key, value, updated_at)
                    VALUES (:k, CAST(:v AS jsonb), now())
                    ON CONFLICT (key) DO UPDATE SET
                        value = EXCLUDED.value,
                        updated_at = now()
                    """
                ),
                {"k": _KEY_ADAPTIVE_THINKING, "v": payload},
            )
        logger.info("adaptive_thinking set to %s (persisted)", enabled)
    except Exception as exc:  # noqa: BLE001
        logger.warning("adaptive_thinking persist failed (in-memory still active): %s", exc)
    return adaptive_thinking_enabled()
