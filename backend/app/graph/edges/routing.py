"""Conditional edges — logic routing tập trung.

Canonical: [agents/02-agent-responsibility.md § Routing & Conditional Edges].
Tất cả nhận `GraphState` (dict) và trả về tên nhánh (khớp map trong graph.py)
hoặc `END`.
"""

from __future__ import annotations

from langgraph.graph import END

from app.graph.state import GraphState

FIT_KEIGO_THRESHOLD = 60
FIT_NURTURE_THRESHOLD = 40
MAX_REVISIONS = 3


def route_ingest(state: GraphState) -> str:
    """Manual seed (P1 MVP) → bỏ qua Senses, vào thẳng Profiler."""
    if state.get("mode") == "from_profile_seed" or state.get("profile_seed"):
        return "profiler"
    return "senses"


def route_after_discovery(state: GraphState) -> str:
    d = state.get("discovery", {})
    if not d.get("company_name") or d.get("company_name") == "不明":
        return "archive"
    if state.get("duplicate"):
        return END
    if d.get("lead_temperature") in ("hot", "warm"):
        return "profiler"
    return "cold_pool"


def route_after_profiler(state: GraphState) -> str:
    score = state.get("profile", {}).get("fit_score", 0) or 0
    if score >= FIT_KEIGO_THRESHOLD:
        return "keigo_copywriter"
    if score >= FIT_NURTURE_THRESHOLD:
        return "nurture_pool"
    return "archive"


def route_after_critic(state: GraphState) -> str:
    """[08-trust-and-autonomy] — P1: critic stub trả `needs_human` → luôn vào HITL."""
    c = state.get("critic", {})
    revision = state.get("outreach", {}).get("revision_count", 0)
    gate = c.get("gate_status", "needs_human")
    if gate == "block":
        return "keigo_copywriter" if revision < MAX_REVISIONS else "human_escalation"
    if gate == "needs_human":
        return "hitl_mail_gate"
    return "compliance_guard"  # pass + low-risk → auto-send


def route_after_hitl_mail(state: GraphState) -> str:
    status = state.get("approvals", {}).get("mail_status", "pending")
    revision = state.get("outreach", {}).get("revision_count", 0)
    if status in ("approved", "edited"):
        return "compliance_guard"
    if status == "rejected" and revision < MAX_REVISIONS:
        return "keigo_copywriter"
    if status == "rejected":
        return "human_escalation"
    return "hitl_mail_gate"  # pending — graph vẫn interrupted


def route_after_compliance(state: GraphState) -> str:
    """[09-security-compliance] — suppressed / thiếu footer → giữ lại."""
    c = state.get("compliance", {})
    if c.get("suppression_hit") or not c.get("legal_footer_included", False):
        return "human_escalation"
    return "outbound_sender"


def route_after_wait_response(state: GraphState) -> str:
    resp = state.get("execution", {}).get("customer_response")
    if resp and resp != "no_reply":
        return "conversation_handler"
    eng = state.get("engagement") or {}
    if eng and eng.get("sequence_step", 0) < eng.get("max_touches", 0) and not eng.get("stop_reason"):
        return "followup_scheduler"
    return END


def route_after_conversation(state: GraphState) -> str:
    conv = state.get("conversation", {})
    if conv.get("booking_status") == "confirmed" or "interested" in conv.get("intent", []):
        return "pitch_architect"
    if "decline" in conv.get("intent", []):
        return "archive"
    return "hitl_mail_gate"


def route_after_proposal_hitl(state: GraphState) -> str:
    status = state.get("approvals", {}).get("proposal_status", "pending")
    if status == "approved":
        return "notify_closer"
    if status == "rejected":
        return "pitch_architect"
    return "hitl_proposal_gate"
