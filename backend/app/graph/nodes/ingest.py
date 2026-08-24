"""Node `ingest_lead` — khởi tạo state cho 1 workflow.

Đọc raw/manual seed; set `current_node`, `pipeline_status=discovered`, emit
`workflow.started`. Không LLM.
"""

from __future__ import annotations

from app.graph.state import GraphState, make_event


async def ingest_lead(state: GraphState) -> dict:
    wid = state["workflow_id"]
    discovery = state.get("discovery", {})
    return {
        "current_node": "ingest_lead",
        "pipeline_status": "discovered",
        "thread_id": state.get("thread_id", wid),
        "events": [
            make_event(
                "workflow.started",
                wid,
                node="ingest_lead",
                company_name=discovery.get("company_name"),
                mode=state.get("mode"),
            ),
            make_event("agent.completed", wid, node="ingest_lead"),
        ],
    }
