"""Dashboard API — KPI, agent stats, autonomy, observability ([06], [08], UI)."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from app.api.v1.endpoints.observability import fetch_usage_totals
from app.core.config import settings
from app.core.database import engine
from app.llm.cost import budget_state

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

_AGENTS = [
    ("senses_structurer", "Senses Agent"),
    ("profiler", "Profiler Agent"),
    ("keigo_copywriter", "Keigo Writer"),
    ("critic_gate", "Critic Gate"),
    ("compliance_guard", "Compliance Guard"),
    ("outbound_sender", "Outbound Sender"),
]


@router.get("/kpi")
async def dashboard_kpi(period: str = "month"):
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    """
                    SELECT
                      count(*) FILTER (WHERE lead_temperature = 'hot') AS hot,
                      count(*) FILTER (WHERE pipeline_status IN ('sent','awaiting_reply','interested','proposal_ready','closed')) AS sent_plus,
                      count(*) FILTER (WHERE pipeline_status IN ('interested','proposal_ready','closed')) AS converted,
                      count(*) AS total
                    FROM workflows WHERE archived_at IS NULL
                    """
                )
            )
        ).mappings().one()
    cost = await budget_state()
    sent_plus = rows["sent_plus"] or 0
    conv = round((rows["converted"] / sent_plus * 100), 1) if sent_plus else 0.0
    return {
        "period": period,
        # Nhãn hiển thị do frontend tự i18n (dashboard.kpi.*); API chỉ trả số.
        "hot_leads": {"value": rows["hot"]},
        "conversion_rate": {"value": conv, "target": 15.0, "unit": "percent"},
        "pipeline_revenue_jpy": {"value": rows["converted"] * 500_000},
        "api_cost_jpy": {
            "value": cost["annual_spent_jpy"],
            "annual_pct": cost["annual_pct"],
            "budget_annual_man": settings.annual_budget_man,
        },
    }


@router.get("/agent-stats")
async def agent_stats():
    async with engine.connect() as conn:
        # Output hôm nay: đếm event `agent.completed` theo node — tích luỹ, KHÔNG
        # phụ thuộc node hiện tại (workflow chạy xuyên qua node nên current_node
        # rớt về 0 sau khi hoàn tất → dùng events mới phản ánh đúng sản lượng).
        out_rows = (
            await conn.execute(
                text(
                    """
                    SELECT payload->>'node' AS node, count(*) AS n
                    FROM workflow_events
                    WHERE event_type = 'agent.completed'
                      AND created_at::date = CURRENT_DATE
                    GROUP BY payload->>'node'
                    """
                )
            )
        ).mappings().all()
        # Node hiện tại (live) — cho trạng thái "running" tức thời + HITL pending.
        live_rows = (
            await conn.execute(
                text("SELECT current_node, count(*) AS n FROM workflows WHERE archived_at IS NULL GROUP BY current_node")
            )
        ).mappings().all()
    output_today = {r["node"]: r["n"] for r in out_rows}
    live = {r["current_node"]: r["n"] for r in live_rows}
    hitl_pending = live.get("hitl_mail_gate", 0)

    agents = []
    for node, label in _AGENTS:
        produced = output_today.get(node, 0)
        if node == "keigo_copywriter" and hitl_pending:
            status = "waiting"
        elif live.get(node) or produced:
            status = "running"
        else:
            status = "idle"
        agents.append(
            {
                "name": node,
                "display_name": label,
                "status": status,
                "today_output_count": produced,
            }
        )
    return {"agents": agents, "hitl_pending": hitl_pending}


@router.get("/autonomy")
async def autonomy_panel():
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    """
                    SELECT
                      count(*) AS total,
                      count(*) FILTER (WHERE state_snapshot->'autonomy'->>'decision_mode' = 'auto') AS auto,
                      count(*) FILTER (WHERE state_snapshot->'autonomy'->>'risk_tier' = 'high') AS high,
                      count(*) FILTER (WHERE state_snapshot->'autonomy'->>'risk_tier' = 'medium') AS medium,
                      count(*) FILTER (WHERE state_snapshot->'autonomy'->>'risk_tier' = 'low') AS low,
                      count(*) FILTER (WHERE state_snapshot->'autonomy'->>'audit_sampled' = 'true') AS audited
                    FROM workflows WHERE state_snapshot ? 'autonomy'
                    """
                )
            )
        ).mappings().one()
    total = rows["total"] or 0
    return {
        "auto_send_rate": round((rows["auto"] / total * 100), 1) if total else 0.0,
        "tier_distribution": {"high": rows["high"], "medium": rows["medium"], "low": rows["low"]},
        "audit_sampled": rows["audited"],
        "kill_switch": "available",
    }


@router.get("/observability")
async def observability():
    usage_24h = await fetch_usage_totals(days=1)
    async with engine.connect() as conn:
        quality = (
            await conn.execute(
                text(
                    """
                    SELECT
                      count(*) AS scored,
                      count(*) FILTER (WHERE (state_snapshot->'grounding'->>'grounded') = 'false') AS ungrounded,
                      count(*) FILTER (WHERE (state_snapshot->'critic'->>'gate_status') = 'block') AS blocked
                    FROM workflows WHERE state_snapshot ? 'critic'
                    """
                )
            )
        ).mappings().one()
    cost = await budget_state()
    scored = quality["scored"] or 0
    return {
        "period_days": 1,
        "usage": usage_24h,
        "traces_today": {
            "calls": usage_24h["calls"],
            "tokens_in": usage_24h["tokens_in"],
            "tokens_out": usage_24h["tokens_out"],
            "tokens_total": usage_24h["tokens_total"],
            "avg_latency_ms": usage_24h["avg_latency_ms"],
            "cost_jpy": usage_24h["cost_jpy"],
        },
        "cost_guard": cost,
        "quality": {
            "grounding_violation_rate": round((quality["ungrounded"] / scored * 100), 1) if scored else 0.0,
            "block_rate": round((quality["blocked"] / scored * 100), 1) if scored else 0.0,
        },
    }
