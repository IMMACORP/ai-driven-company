"""Node closing (P2 stub): pitch_architect, hitl_proposal_gate, notify_closer.

P1 không reach. Milestone Phase 2 hiện thực proposal + HITL #2 + notify Genba.
"""

from __future__ import annotations

from app.graph.state import GraphState, make_event


async def pitch_architect(state: GraphState) -> dict:
    wid = state["workflow_id"]
    return {
        "current_node": "pitch_architect",
        "pipeline_status": "proposal_ready",
        "proposal": {
            "slide_deck_path": "",
            "slide_count": 0,
            "embedded_case_studies": [],
            "architect_rationale": "P2 stub",
        },
        "events": [make_event("agent.completed", wid, node="pitch_architect")],
    }


async def hitl_proposal_gate(state: GraphState) -> dict:
    wid = state["workflow_id"]
    approvals = state.get("approvals", {})
    return {
        "current_node": "hitl_proposal_gate",
        "approvals": {**approvals, "proposal_status": approvals.get("proposal_status", "pending")},
        "events": [make_event("hitl.resolved", wid, node="hitl_proposal_gate")],
    }


async def notify_closer(state: GraphState) -> dict:
    wid = state["workflow_id"]
    return {
        "current_node": "notify_closer",
        "pipeline_status": "closed",
        "events": [make_event("workflow.completed", wid, node="notify_closer")],
    }
