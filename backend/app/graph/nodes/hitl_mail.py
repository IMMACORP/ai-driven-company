"""Node `hitl_mail_gate` — điểm interrupt HITL #1.

Graph `interrupt_before` node này → PAUSE trước khi body chạy (lúc đó runner
set `pending_approval` + emit `hitl.requested`). Khi resume (sau `POST
/approvals`), body chạy, đọc `approvals.mail_status` → route_after_hitl_mail.
"""

from __future__ import annotations

from app.graph.state import GraphState, make_event


async def hitl_mail_gate(state: GraphState) -> dict:
    wid = state["workflow_id"]
    approvals = state.get("approvals", {})
    return {
        "current_node": "hitl_mail_gate",
        "pipeline_status": "pending_approval",
        "approvals": {**approvals, "mail_status": approvals.get("mail_status", "pending")},
        "events": [
            make_event(
                "hitl.resolved",
                wid,
                node="hitl_mail_gate",
                decision=approvals.get("mail_status"),
            )
        ],
    }
