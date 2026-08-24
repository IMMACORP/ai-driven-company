"""Node `senses_structurer` — chuẩn hóa `discovery` (M2).

Contact discovery + pre-filter chạy ở Senses Batch ([graph/senses_batch.py])
TRƯỚC khi spawn workflow; node này chuẩn hóa & bảo toàn các field đã enrich
(homepage_url/contact_channel/corporate_number/directory_url/contact_email).
"""

from __future__ import annotations

from app.graph.state import GraphState, make_event, now_iso

_CARRY_FIELDS = (
    "source_platform", "raw_lead_id", "company_name", "corporate_number",
    "name_normalized", "directory_url", "homepage_url", "contact_channel",
    "contact_email", "posted_need",
)


async def senses_structurer(state: GraphState) -> dict:
    wid = state["workflow_id"]
    raw = state.get("raw_listing", {})
    incoming = {**state.get("discovery", {})}
    for f in _CARRY_FIELDS:
        if f not in incoming and f in raw:
            incoming[f] = raw[f]

    discovery = {
        **incoming,
        "source_platform": incoming.get("source_platform", "manual"),
        "raw_lead_id": incoming.get("raw_lead_id", wid),
        "company_name": incoming.get("company_name"),
        "pain_points_raw": incoming.get("pain_points_raw", []),
        "discovered_at": incoming.get("discovered_at") or now_iso(),
        "lead_temperature": incoming.get("lead_temperature", "warm"),
    }
    return {
        "current_node": "senses_structurer",
        "pipeline_status": "discovered",
        "discovery": discovery,
        "events": [
            make_event(
                "agent.completed",
                wid,
                node="senses_structurer",
                contact_channel=discovery.get("contact_channel"),
            )
        ],
    }
