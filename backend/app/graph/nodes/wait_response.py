"""Node `wait_response` — P2 interrupt (sleep tới reply/timeout).

P1 không reach (outbound_sender → END). Stub giữ cho graph phase ≥ 2.
"""

from __future__ import annotations

from app.graph.state import GraphState, make_event

WAIT_RESPONSE_TIMEOUT_DAYS = 14


async def wait_response(state: GraphState) -> dict:
    wid = state["workflow_id"]
    resp = state.get("execution", {}).get("customer_response")
    if resp and resp != "no_reply":
        status = "interested" if resp == "interested" else "archived"
    else:
        status = "awaiting_reply"
    return {
        "current_node": "wait_response",
        "pipeline_status": status,
        "events": [make_event("agent.completed", wid, node="wait_response", customer_response=resp)],
    }
