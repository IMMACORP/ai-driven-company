"""Cost tracking + circuit breaker ([08-observability §3], [10 §2]).

Giá Bedrock (USD/1M token): Opus 5/25, Sonnet 3/15, Haiku 1/5; ~160 JPY/USD.
Ghi node_traces + cost_daily_rollup; breaker đọc tổng chi phí/ngày vs cap.
"""

from __future__ import annotations

import json
import logging

from sqlalchemy import text

from app.core.config import settings
from app.core.database import engine

logger = logging.getLogger("ai_revenue.cost")

USD_JPY = 160.0
# (input_usd_per_1M, output_usd_per_1M)
_PRICES = {"opus": (5.0, 25.0), "sonnet": (3.0, 15.0), "haiku": (1.0, 5.0), "embed": (0.02, 0.0)}


def _tier(model_id: str) -> str:
    m = (model_id or "").lower()
    if "opus" in m:
        return "opus"
    if "sonnet" in m:
        return "sonnet"
    if "haiku" in m:
        return "haiku"
    if "embed" in m or "titan" in m:
        return "embed"
    return "haiku"


def compute_cost_jpy(model_id: str, tokens_in: int, tokens_out: int) -> float:
    pin, pout = _PRICES[_tier(model_id)]
    return round((tokens_in / 1e6 * pin + tokens_out / 1e6 * pout) * USD_JPY, 4)


async def record_cost(
    *, agent: str, model_id: str, tokens_in: int, tokens_out: int,
    workflow_id: str | None = None, node: str | None = None, latency_ms: int | None = None,
    detail: dict | None = None,
) -> float:
    cost = compute_cost_jpy(model_id, tokens_in, tokens_out)
    detail_json = json.dumps(detail or {}, ensure_ascii=False)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    """
                    INSERT INTO node_traces (
                        workflow_id, node, model, tokens_in, tokens_out, cost_jpy, latency_ms, detail
                    )
                    VALUES (CAST(:w AS uuid), :node, :model, :ti, :to, :cost, :lat, CAST(:detail AS jsonb))
                    """
                ),
                {"w": workflow_id, "node": node or agent, "model": model_id,
                 "ti": tokens_in, "to": tokens_out, "cost": cost, "lat": latency_ms,
                 "detail": detail_json},
            )
            await conn.execute(
                text(
                    """
                    INSERT INTO cost_daily_rollup (rollup_date, model, agent, calls, tokens_in, tokens_out, cost_jpy)
                    VALUES (CURRENT_DATE, :model, :agent, 1, :ti, :to, :cost)
                    ON CONFLICT (rollup_date, model, agent) DO UPDATE SET
                        calls = cost_daily_rollup.calls + 1,
                        tokens_in = cost_daily_rollup.tokens_in + EXCLUDED.tokens_in,
                        tokens_out = cost_daily_rollup.tokens_out + EXCLUDED.tokens_out,
                        cost_jpy = cost_daily_rollup.cost_jpy + EXCLUDED.cost_jpy
                    """
                ),
                {"model": model_id, "agent": agent, "ti": tokens_in, "to": tokens_out, "cost": cost},
            )
    except Exception as exc:  # noqa: BLE001 — cost tracking không được chặn luồng chính
        logger.warning("record_cost skipped: %s", exc)
    return cost


async def budget_state() -> dict:
    """Trạng thái cost circuit breaker (daily + annual)."""
    async with engine.connect() as conn:
        daily = (
            await conn.execute(
                text("SELECT COALESCE(SUM(cost_jpy),0) FROM cost_daily_rollup WHERE rollup_date = CURRENT_DATE")
            )
        ).scalar_one()
        annual = (
            await conn.execute(
                text("SELECT COALESCE(SUM(cost_jpy),0) FROM cost_daily_rollup WHERE rollup_date >= date_trunc('year', CURRENT_DATE)")
            )
        ).scalar_one()
    daily = float(daily)
    daily_cap = settings.daily_budget_jpy
    annual_cap = settings.annual_budget_man * 10_000  # man → JPY
    return {
        "daily_spent_jpy": round(daily, 2),
        "daily_cap_jpy": daily_cap,
        "breaker": bool(daily_cap and daily >= daily_cap),
        "annual_spent_jpy": round(float(annual), 2),
        "annual_budget_jpy": annual_cap,
        "annual_pct": round(float(annual) / annual_cap * 100, 2) if annual_cap else 0.0,
    }


async def breaker_tripped() -> bool:
    return (await budget_state())["breaker"]
