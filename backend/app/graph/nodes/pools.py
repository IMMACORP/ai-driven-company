"""Node terminal/side: cold_pool, nurture_pool, archive, human_escalation.

P1 stub — set pipeline_status tương ứng, emit event. Bảng `cold_leads_pool`/
`nurture_leads_pool` persistence để Milestone sau.
"""

from __future__ import annotations

from app.graph.state import GraphState, make_event


async def cold_pool(state: GraphState) -> dict:
    wid = state["workflow_id"]
    return {
        "current_node": "cold_pool",
        "pipeline_status": "archived",
        "events": [make_event("agent.completed", wid, node="cold_pool")],
    }


async def nurture_pool(state: GraphState) -> dict:
    wid = state["workflow_id"]
    return {
        "current_node": "nurture_pool",
        "pipeline_status": "nurturing",
        "events": [make_event("agent.completed", wid, node="nurture_pool")],
    }


async def archive(state: GraphState) -> dict:
    wid = state["workflow_id"]
    return {
        "current_node": "archive",
        "pipeline_status": "archived",
        "events": [make_event("agent.completed", wid, node="archive")],
    }


async def human_escalation(state: GraphState) -> dict:
    wid = state["workflow_id"]
    return {
        "current_node": "human_escalation",
        "pipeline_status": "escalated",
        "events": [make_event("agent.completed", wid, node="human_escalation")],
    }
