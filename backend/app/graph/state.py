"""Shared State Contract — `ClientProfileObject` cho LangGraph.

Canonical: [agents/02-agent-responsibility.md § Shared State Contract] +
[agents/05-agent-graph-flow.md § State schema & reducers]. Mirror với
`frontend/src/types/workflow.ts` và Postgres `workflows.state_snapshot`.

Quy tắc merge:
- Namespace (`discovery`, `profile`, `outreach`, ...): node tự merge rồi ghi đè.
- `errors`, `events`: reducer append (`operator.add`).
"""

from __future__ import annotations

import operator
from datetime import datetime, timezone
from typing import Annotated, Any, Literal, TypedDict
from uuid import uuid4

# ── Enums (compile-time) — khớp 002_enums.sql & 06-agent-api-contract ──
AgentNodeName = Literal[
    "ingest_lead",
    "senses_structurer",
    "planner",
    "profiler",
    "keigo_copywriter",
    "critic_gate",
    "hitl_mail_gate",
    "compliance_guard",
    "outbound_sender",
    "wait_response",
    "followup_scheduler",
    "conversation_handler",
    "pitch_architect",
    "hitl_proposal_gate",
    "notify_closer",
    "cold_pool",
    "nurture_pool",
    "archive",
    "human_escalation",
]

PipelineStatusName = Literal[
    "discovered",
    "profiled",
    "drafted",
    "pending_approval",
    "sent",
    "awaiting_reply",
    "interested",
    "proposal_ready",
    "closed",
    "archived",
    "nurturing",
    "nurturing_followup",
    "escalated",
]


class GraphState(TypedDict, total=False):
    # ── Metadata luồng ──
    workflow_id: str
    thread_id: str
    # Company (thực thể độc lập) mà workflow này thuộc về. Set lúc create_from_seed
    # (resolve/merge theo tên+địa chỉ) → dùng để đồng bộ state workflow ↔ company.
    company_id: str
    current_node: AgentNodeName
    pipeline_status: PipelineStatusName
    segment_key: str
    # Chỉ set khi tên công ty trùng với workflow khác lúc tạo: chuỗi "yyyymmdd".
    # Trung tính ngôn ngữ — frontend ghép hậu tố "(ngày update: …)"/"（更新日: …）"
    # theo locale người xem. company_name trong DB giữ TÊN GỐC (sạch), email dùng
    # discovery.company_name như thường.
    name_dedupe_date: str

    # ── Namespace mỗi Agent ghi (merge thủ công, ghi đè) ──
    discovery: dict[str, Any]
    profile: dict[str, Any]
    outreach: dict[str, Any]
    approvals: dict[str, Any]
    proposal: dict[str, Any]
    execution: dict[str, Any]
    grounding: dict[str, Any]
    critic: dict[str, Any]
    autonomy: dict[str, Any]
    engagement: dict[str, Any]
    conversation: dict[str, Any]
    compliance: dict[str, Any]

    # ── Reducer append ──
    errors: Annotated[list[dict[str, Any]], operator.add]
    events: Annotated[list[dict[str, Any]], operator.add]

    # ── Internal (không xuất ra API; điều khiển routing) ──
    mode: str  # from_profile_seed | from_listing | manual_discovery
    profile_seed: dict[str, Any]
    raw_listing: dict[str, Any]
    duplicate: bool


# ── Helpers ──
def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_event(
    event_type: str,
    workflow_id: str,
    node: str | None = None,
    **data: Any,
) -> dict[str, Any]:
    """Tạo event chuẩn để append vào `events[]` → fan-out SSE."""
    return {
        "id": f"evt_{uuid4().hex}",
        "type": event_type,
        "workflow_id": workflow_id,
        "node": node,
        "at": now_iso(),
        "data": data,
    }
