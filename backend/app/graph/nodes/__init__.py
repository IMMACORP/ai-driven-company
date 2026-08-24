"""Node registry — export tất cả node fn cho graph.py."""

from app.graph.nodes.closing import (
    hitl_proposal_gate,
    notify_closer,
    pitch_architect,
)
from app.graph.nodes.compliance import compliance_guard
from app.graph.nodes.copywriter import keigo_copywriter
from app.graph.nodes.critic_gate import critic_gate
from app.graph.nodes.engagement import conversation_handler, followup_scheduler
from app.graph.nodes.hitl_mail import hitl_mail_gate
from app.graph.nodes.ingest import ingest_lead
from app.graph.nodes.outbound import outbound_sender
from app.graph.nodes.pools import archive, cold_pool, human_escalation, nurture_pool
from app.graph.nodes.profiler import profiler
from app.graph.nodes.senses import senses_structurer
from app.graph.nodes.wait_response import wait_response

__all__ = [
    "ingest_lead",
    "senses_structurer",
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
