"""Observability API — agent activity timeline + LLM token/cost usage."""

from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import text

from app.core.database import engine
from app.core.runtime_settings import adaptive_thinking_enabled, fetch_adaptive_thinking_enabled, set_adaptive_thinking

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

_KNOWN_AGENTS = [
    "ingest_lead",
    "senses_structurer",
    "profiler",
    "keigo_copywriter",
    "critic_gate",
    "critic_keigo_judge",
    "compliance_guard",
    "outbound_sender",
    "wait_response",
    "followup_scheduler",
    "conversation_handler",
    "sdr_classify",
    "sdr_reply",
    "hitl_mail_gate",
    "pitch_architect",
]


def _short_model(model: str | None) -> str:
    if not model:
        return "—"
    return model.rsplit(".", 1)[-1] if "." in model else model


def _period_sql(expr: str, days: int) -> str:
    """days=1 → ngày lịch (khớp cost_daily_rollup); >1 → rolling window."""
    if days == 1:
        return f"({expr})::date = CURRENT_DATE"
    return f"({expr}) >= now() - make_interval(days => :days)"


def _usage_totals_row(totals) -> dict:
    tokens_in = int(totals["tokens_in"])
    tokens_out = int(totals["tokens_out"])
    return {
        "calls": int(totals["calls"] or 0),
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "tokens_total": tokens_in + tokens_out,
        "cost_jpy": round(float(totals["cost_jpy"] or 0), 4),
        "avg_latency_ms": round(float(totals["avg_latency_ms"] or 0), 1),
    }


async def fetch_usage_totals(days: int = 1, agent: str | None = None) -> dict:
    """Tổng hợp LLM usage — cùng logic với GET /dashboard/usage."""
    params: dict = {"days": days}
    agent_clause = ""
    if agent:
        params["agent"] = agent
        agent_clause = "AND nt.node = :agent"
    totals_sql = f"""
    SELECT
        count(*) AS calls,
        COALESCE(sum(tokens_in), 0) AS tokens_in,
        COALESCE(sum(tokens_out), 0) AS tokens_out,
        COALESCE(sum(cost_jpy), 0) AS cost_jpy,
        COALESCE(avg(latency_ms), 0) AS avg_latency_ms
    FROM node_traces nt
    WHERE {_period_sql("nt.created_at", days)}
      {agent_clause}
    """
    async with engine.connect() as conn:
        totals = (await conn.execute(text(totals_sql), params)).mappings().one()
    row = _usage_totals_row(totals)
    row["days"] = days
    row["period"] = "calendar_day" if days == 1 else "rolling"
    return row


class RuntimeSettingsBody(BaseModel):
    adaptive_thinking: bool


@router.get("/runtime-settings")
async def get_runtime_settings():
    enabled = await fetch_adaptive_thinking_enabled()
    return {"adaptive_thinking": enabled}


@router.put("/runtime-settings")
async def update_runtime_settings(body: RuntimeSettingsBody):
    enabled = await set_adaptive_thinking(body.adaptive_thinking)
    return {"adaptive_thinking": enabled}


@router.get("/activity")
async def list_activity(
    agent: str | None = None,
    workflow_id: str | None = None,
    days: int = Query(7, ge=1, le=90),
    limit: int = Query(50, ge=1, le=200),
    page: int = Query(1, ge=1),
):
    """Timeline hoạt động agent: graph events + LLM calls (+ tool invocations)."""
    offset = (page - 1) * limit
    params: dict = {"days": days, "limit": limit, "offset": offset}
    agent_clause_ev = ""
    agent_clause_nt = ""
    agent_clause_ti = ""
    wf_clause = ""
    if agent:
        params["agent"] = agent
        agent_clause_ev = "AND ev->>'node' = :agent"
        agent_clause_nt = "AND nt.node = :agent"
        agent_clause_ti = "AND ti.tool_name ILIKE '%' || :agent || '%'"
    if workflow_id:
        params["wid"] = workflow_id
        wf_clause = "AND w.workflow_id = CAST(:wid AS uuid)"

    ev_time = _period_sql("COALESCE((ev->>'at')::timestamptz, w.updated_at)", days)
    nt_time = _period_sql("nt.created_at", days)
    ti_time = _period_sql("ti.created_at", days)

    sql = f"""
    WITH timeline AS (
        SELECT
            'agent_event'::text AS kind,
            COALESCE(ev->>'id', ev->>'type' || '_' || w.workflow_id::text) AS entry_id,
            w.workflow_id::text AS workflow_id,
            w.company_name,
            ev->>'node' AS agent,
            ev->>'type' AS event_type,
            COALESCE((ev->>'at')::timestamptz, w.updated_at) AS at,
            ev->'data' AS detail,
            NULL::text AS model,
            NULL::int AS tokens_in,
            NULL::int AS tokens_out,
            NULL::numeric AS cost_jpy,
            NULL::int AS latency_ms
        FROM workflows w
        CROSS JOIN LATERAL jsonb_array_elements(COALESCE(w.state_snapshot->'events', '[]'::jsonb)) ev
        WHERE w.archived_at IS NULL
          AND {ev_time}
          {wf_clause}
          {agent_clause_ev}

        UNION ALL

        SELECT
            'llm_call',
            'nt_' || nt.id::text,
            nt.workflow_id::text,
            w.company_name,
            nt.node,
            'llm.invoke',
            nt.created_at,
            COALESCE(nt.detail, '{{}}'::jsonb) AS detail,
            nt.model,
            nt.tokens_in,
            nt.tokens_out,
            nt.cost_jpy,
            nt.latency_ms
        FROM node_traces nt
        LEFT JOIN workflows w ON w.workflow_id = nt.workflow_id
        WHERE {nt_time}
          {agent_clause_nt}
          {"AND nt.workflow_id = CAST(:wid AS uuid)" if workflow_id else ""}

        UNION ALL

        SELECT
            'tool_call',
            'ti_' || ti.id::text,
            ti.workflow_id::text,
            w.company_name,
            COALESCE(ti.mcp_server, ti.tool_name),
            CASE WHEN ti.success THEN 'tool.success' ELSE 'tool.error' END,
            ti.created_at,
            jsonb_build_object('tool_name', ti.tool_name, 'duration_ms', ti.duration_ms, 'error_code', ti.error_code),
            NULL, NULL, NULL, NULL, ti.duration_ms
        FROM tool_invocations ti
        LEFT JOIN workflows w ON w.workflow_id = ti.workflow_id
        WHERE {ti_time}
          {agent_clause_ti}
          {"AND ti.workflow_id = CAST(:wid AS uuid)" if workflow_id else ""}
    )
    SELECT * FROM timeline
    ORDER BY at DESC NULLS LAST
    LIMIT :limit OFFSET :offset
    """

    count_sql = f"""
    WITH timeline AS (
        SELECT 1
        FROM workflows w
        CROSS JOIN LATERAL jsonb_array_elements(COALESCE(w.state_snapshot->'events', '[]'::jsonb)) ev
        WHERE w.archived_at IS NULL
          AND {ev_time}
          {wf_clause} {agent_clause_ev}
        UNION ALL
        SELECT 1 FROM node_traces nt
        WHERE {nt_time}
          {agent_clause_nt}
          {"AND nt.workflow_id = CAST(:wid AS uuid)" if workflow_id else ""}
        UNION ALL
        SELECT 1 FROM tool_invocations ti
        WHERE {ti_time}
          {agent_clause_ti}
          {"AND ti.workflow_id = CAST(:wid AS uuid)" if workflow_id else ""}
    )
    SELECT count(*) FROM timeline
    """

    async with engine.connect() as conn:
        total = (await conn.execute(text(count_sql), params)).scalar_one()
        rows = (await conn.execute(text(sql), params)).mappings().all()

    data = []
    for r in rows:
        at = r["at"]
        data.append(
            {
                "id": r["entry_id"],
                "kind": r["kind"],
                "at": at.isoformat() if at else None,
                "workflow_id": r["workflow_id"],
                "company_name": r["company_name"],
                "agent": r["agent"],
                "event_type": r["event_type"],
                "detail": r["detail"] or {},
                "model": _short_model(r["model"]),
                "model_id": r["model"],
                "tokens_in": r["tokens_in"],
                "tokens_out": r["tokens_out"],
                "cost_jpy": float(r["cost_jpy"]) if r["cost_jpy"] is not None else None,
                "latency_ms": r["latency_ms"],
            }
        )

    return {
        "data": data,
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "has_next": page * limit < total,
            "days": days,
            "agents": _KNOWN_AGENTS,
        },
    }


_AUDIT_CATEGORIES = ["workflow", "approval", "llm", "tool", "email", "scan", "api", "system"]

# CTE gộp mọi nguồn log về 1 schema chung (category, level, at, ...). Dùng cho cả
# query dữ liệu lẫn đếm theo category. `:since` = mốc thời gian (rolling window).
_AUDIT_CTE = """
WITH audit AS (
    -- Vòng đời workflow + quyết định duyệt (HITL) + sự kiện hệ thống — từ workflow_events
    SELECT
        'we_' || we.id::text AS id,
        CASE
            WHEN we.event_type LIKE 'hitl.%' THEN 'approval'
            WHEN we.event_type LIKE 'budget.%' OR we.event_type LIKE '%error%' THEN 'system'
            ELSE 'workflow'
        END AS category,
        CASE
            WHEN we.event_type LIKE '%error%' OR we.event_type LIKE 'budget.%' THEN 'error'
            WHEN we.event_type IN ('workflow.completed', 'hitl.resolved') THEN 'success'
            WHEN we.event_type = 'hitl.requested' THEN 'warning'
            ELSE 'info'
        END AS level,
        we.created_at AS at,
        we.event_type AS event_type,
        we.payload->>'node' AS actor,
        we.workflow_id::text AS workflow_id,
        w.company_name AS company_name,
        COALESCE(we.payload->>'node', we.event_type) AS summary,
        we.payload AS detail
    FROM workflow_events we
    LEFT JOIN workflows w ON w.workflow_id = we.workflow_id
    WHERE we.created_at >= now() - make_interval(days => :days)

    UNION ALL
    -- Gọi LLM
    SELECT
        'nt_' || nt.id::text,
        'llm',
        CASE WHEN nt.status IS NULL OR nt.status = 'ok' THEN 'info' ELSE 'error' END,
        nt.created_at, 'llm.invoke', nt.node, nt.workflow_id::text, w.company_name,
        nt.node,
        COALESCE(nt.detail, '{}'::jsonb) || jsonb_build_object(
            'model', nt.model, 'tokens_in', nt.tokens_in, 'tokens_out', nt.tokens_out,
            'cost_jpy', nt.cost_jpy, 'latency_ms', nt.latency_ms, 'status', nt.status)
    FROM node_traces nt
    LEFT JOIN workflows w ON w.workflow_id = nt.workflow_id
    WHERE nt.created_at >= now() - make_interval(days => :days)

    UNION ALL
    -- Gọi tool (MCP)
    SELECT
        'ti_' || ti.id::text,
        'tool',
        CASE WHEN ti.success THEN 'info' ELSE 'error' END,
        ti.created_at,
        CASE WHEN ti.success THEN 'tool.success' ELSE 'tool.error' END,
        COALESCE(ti.mcp_server, ti.tool_name), ti.workflow_id::text, w.company_name,
        ti.tool_name,
        jsonb_build_object('tool_name', ti.tool_name, 'mcp_server', ti.mcp_server,
            'duration_ms', ti.duration_ms, 'error_code', ti.error_code, 'success', ti.success)
    FROM tool_invocations ti
    LEFT JOIN workflows w ON w.workflow_id = ti.workflow_id
    WHERE ti.created_at >= now() - make_interval(days => :days)

    UNION ALL
    -- Email gửi đi
    SELECT
        'sl_' || sl.idempotency_key,
        'email',
        CASE WHEN sl.status = 'error' THEN 'error' ELSE 'success' END,
        sl.sent_at, 'email.' || sl.status, NULL, sl.workflow_id::text, w.company_name,
        sl.to_email,
        jsonb_build_object('to_email', sl.to_email, 'status', sl.status,
            'message_id', sl.message_id, 'corporate_number', sl.corporate_number)
    FROM send_log sl
    LEFT JOIN workflows w ON w.workflow_id = sl.workflow_id
    WHERE sl.sent_at >= now() - make_interval(days => :days)

    UNION ALL
    -- Job quét/nhập lead (Senses/Excel)
    SELECT
        'sj_' || sj.job_id::text,
        'scan',
        CASE WHEN sj.status = 'failed' THEN 'error'
             WHEN sj.status = 'completed' THEN 'success'
             WHEN sj.status = 'running' THEN 'warning' ELSE 'info' END,
        COALESCE(sj.completed_at, sj.started_at, sj.created_at), 'scan.' || sj.status,
        array_to_string(sj.platforms, ','), NULL, NULL,
        'leads=' || sj.leads_found || ' workflows=' || sj.workflows_spawned,
        jsonb_build_object('platforms', sj.platforms, 'status', sj.status,
            'leads_found', sj.leads_found, 'workflows_spawned', sj.workflows_spawned,
            'error', sj.error_message)
    FROM senses_scan_jobs sj
    WHERE COALESCE(sj.completed_at, sj.started_at, sj.created_at) >= now() - make_interval(days => :days)

    UNION ALL
    -- Điều tra (enrich) company theo tên — InvestigationService.
    -- Dùng chung category 'tool' (điều tra chạy qua MCP tool: web_search/crawl/registry).
    SELECT
        'ie_' || ie.id::text,
        'tool',
        ie.level,
        ie.created_at,
        ie.event_type,
        NULL,
        NULL,
        ie.company_name,
        ie.summary,
        ie.detail
    FROM investigation_events ie
    WHERE ie.created_at >= now() - make_interval(days => :days)

    UNION ALL
    -- Lỗi/cảnh báo cấp ứng dụng (exception, HTTP 5xx, log lỗi) — từ app_logs.
    -- Lỗi API (logger 'ai_revenue.api', do middleware ghi) → loại 'api'; còn lại 'system'.
    SELECT
        'al_' || al.id::text,
        CASE WHEN al.logger LIKE 'ai_revenue.api%' THEN 'api' ELSE 'system' END,
        CASE WHEN al.level IN ('ERROR', 'CRITICAL') THEN 'error' ELSE 'warning' END,
        al.created_at,
        CASE WHEN al.logger LIKE 'ai_revenue.api%' THEN 'api.' || lower(al.level)
             ELSE 'app.' || lower(al.level) END,
        al.logger,
        al.workflow_id::text,
        NULL,
        al.message,
        al.detail
    FROM app_logs al
    WHERE al.created_at >= now() - make_interval(days => :days)
)
"""


@router.get("/audit")
async def list_audit(
    category: str | None = None,
    level: str | None = None,
    q: str | None = None,
    days: int = Query(7, ge=1, le=90),
    limit: int = Query(50, ge=1, le=200),
    page: int = Query(1, ge=1),
):
    """Audit log — gộp & phân loại mọi log ứng dụng (workflow/approval/llm/tool/email/scan)."""
    offset = (page - 1) * limit
    cats = [c.strip() for c in category.split(",") if c.strip()] if category else None
    levels = [l.strip() for l in level.split(",") if l.strip()] if level else None
    params: dict = {
        "days": days, "limit": limit, "offset": offset,
        "cats": cats, "levels": levels, "q": q or None,
    }
    filt = """
        WHERE (CAST(:cats AS text[]) IS NULL OR category = ANY(CAST(:cats AS text[])))
          AND (CAST(:levels AS text[]) IS NULL OR level = ANY(CAST(:levels AS text[])))
          AND (CAST(:q AS text) IS NULL OR summary ILIKE '%' || :q || '%' OR event_type ILIKE '%' || :q || '%')
    """
    data_sql = _AUDIT_CTE + f"""
        SELECT * FROM audit {filt}
        ORDER BY at DESC NULLS LAST
        LIMIT :limit OFFSET :offset
    """
    count_sql = _AUDIT_CTE + f"SELECT count(*) FROM audit {filt}"
    # Đếm theo category trên toàn kỳ (không áp filter category) — cho chip lọc.
    cat_sql = _AUDIT_CTE + "SELECT category, count(*) AS n FROM audit GROUP BY category"

    async with engine.connect() as conn:
        total = (await conn.execute(text(count_sql), params)).scalar_one()
        rows = (await conn.execute(text(data_sql), params)).mappings().all()
        cat_rows = (await conn.execute(text(cat_sql), {"days": days})).mappings().all()

    counts = {r["category"]: int(r["n"]) for r in cat_rows}
    data = [
        {
            "id": r["id"],
            "category": r["category"],
            "level": r["level"],
            "at": r["at"].isoformat() if r["at"] else None,
            "event_type": r["event_type"],
            "actor": r["actor"],
            "workflow_id": r["workflow_id"],
            "company_name": r["company_name"],
            "summary": r["summary"],
            "detail": r["detail"] or {},
        }
        for r in rows
    ]
    return {
        "data": data,
        "meta": {
            "page": page, "limit": limit, "total": total,
            "has_next": page * limit < total, "days": days,
            "categories": _AUDIT_CATEGORIES,
            "category_counts": counts,
        },
    }


@router.get("/usage")
async def list_usage(
    agent: str | None = None,
    days: int = Query(7, ge=1, le=90),
    limit: int = Query(50, ge=1, le=200),
    page: int = Query(1, ge=1),
):
    """Chi tiết LLM usage: thời gian, model, tokens, cost + tổng hợp theo agent."""
    offset = (page - 1) * limit
    params: dict = {"days": days, "limit": limit, "offset": offset}
    agent_clause = "AND nt.node = :agent" if agent else ""
    if agent:
        params["agent"] = agent

    nt_time = _period_sql("nt.created_at", days)

    traces_sql = f"""
    SELECT
        nt.id,
        nt.workflow_id::text AS workflow_id,
        w.company_name,
        nt.node AS agent,
        nt.model,
        nt.tokens_in,
        nt.tokens_out,
        nt.cost_jpy,
        nt.latency_ms,
        nt.status,
        nt.created_at
    FROM node_traces nt
    LEFT JOIN workflows w ON w.workflow_id = nt.workflow_id
    WHERE {nt_time}
      {agent_clause}
    ORDER BY nt.created_at DESC
    LIMIT :limit OFFSET :offset
    """

    count_sql = f"""
    SELECT count(*) FROM node_traces nt
    WHERE {nt_time}
      {agent_clause}
    """

    summary_sql = f"""
    SELECT
        nt.node AS agent,
        nt.model,
        count(*) AS calls,
        COALESCE(sum(nt.tokens_in), 0) AS tokens_in,
        COALESCE(sum(nt.tokens_out), 0) AS tokens_out,
        COALESCE(sum(nt.cost_jpy), 0) AS cost_jpy,
        COALESCE(avg(nt.latency_ms), 0) AS avg_latency_ms
    FROM node_traces nt
    WHERE {nt_time}
      {agent_clause}
    GROUP BY nt.node, nt.model
    ORDER BY sum(nt.cost_jpy) DESC NULLS LAST
    """

    async with engine.connect() as conn:
        total = (await conn.execute(text(count_sql), params)).scalar_one()
        traces = (await conn.execute(text(traces_sql), params)).mappings().all()
        summary = (await conn.execute(text(summary_sql), params)).mappings().all()

    totals = await fetch_usage_totals(days=days, agent=agent)

    def _trace_row(r):
        return {
            "id": r["id"],
            "at": r["created_at"].isoformat() if r["created_at"] else None,
            "workflow_id": r["workflow_id"],
            "company_name": r["company_name"],
            "agent": r["agent"],
            "model": _short_model(r["model"]),
            "model_id": r["model"],
            "tokens_in": r["tokens_in"],
            "tokens_out": r["tokens_out"],
            "tokens_total": (r["tokens_in"] or 0) + (r["tokens_out"] or 0),
            "cost_jpy": round(float(r["cost_jpy"] or 0), 4),
            "latency_ms": r["latency_ms"],
            "status": r["status"],
        }

    return {
        "traces": {"data": [_trace_row(r) for r in traces], "meta": {"page": page, "limit": limit, "total": total, "has_next": page * limit < total}},
        "summary": [
            {
                "agent": r["agent"],
                "model": _short_model(r["model"]),
                "model_id": r["model"],
                "calls": r["calls"],
                "tokens_in": int(r["tokens_in"]),
                "tokens_out": int(r["tokens_out"]),
                "tokens_total": int(r["tokens_in"]) + int(r["tokens_out"]),
                "cost_jpy": round(float(r["cost_jpy"]), 4),
                "avg_latency_ms": round(float(r["avg_latency_ms"]), 1),
            }
            for r in summary
        ],
        "totals": totals,
        "meta": {"days": days, "period": "calendar_day" if days == 1 else "rolling", "agents": _KNOWN_AGENTS},
    }
