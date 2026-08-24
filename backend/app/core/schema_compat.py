"""Idempotent DDL bổ sung — DB migrate trước khi có migration 017."""

from __future__ import annotations

import logging

from sqlalchemy import text

from app.core.database import engine

logger = logging.getLogger("ai_revenue.schema")


async def apply_observability_patches() -> None:
    """Thêm `node_traces.detail` nếu thiếu (thinking / output preview)."""
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    """
                    ALTER TABLE node_traces
                        ADD COLUMN IF NOT EXISTS detail JSONB NOT NULL DEFAULT '{}'
                    """
                )
            )
            await conn.execute(
                text(
                    """
                    CREATE TABLE IF NOT EXISTS app_runtime_settings (
                        key         TEXT PRIMARY KEY,
                        value       JSONB NOT NULL DEFAULT '{}',
                        updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
                    )
                    """
                )
            )
    except Exception as exc:  # noqa: BLE001 — không chặn startup
        logger.warning("observability schema patch skipped: %s", exc)
