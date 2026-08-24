"""Compile Main Outbound Graph.

Canonical: [agents/05-agent-graph-flow.md § Compile graph]. Phase-aware:
- **P1** (`phase=1`): `outbound_sender → END`, interrupt chỉ ở `hitl_mail_gate`
  (wait_response/proposal là P2). Demo #1: seed → HITL → approve → END (mock send).
- **P2+**: `outbound_sender → wait_response`, thêm interrupt `wait_response` +
  `hitl_proposal_gate`.
"""

from __future__ import annotations

from langgraph.graph import END, StateGraph

from app.graph import nodes
from app.graph.edges.routing import (
    route_after_compliance,
    route_after_conversation,
    route_after_critic,
    route_after_discovery,
    route_after_hitl_mail,
    route_after_profiler,
    route_after_proposal_hitl,
    route_after_wait_response,
    route_ingest,
)
from app.graph.state import GraphState

GRAPH_VERSION = "Outbound B2B Sales Flow v2.6"


def build_outbound_graph(checkpointer, phase: int = 1):
    g = StateGraph(GraphState)

    # ── Nodes ──
    g.add_node("ingest_lead", nodes.ingest_lead)
    g.add_node("senses_structurer", nodes.senses_structurer)
    g.add_node("profiler", nodes.profiler)
    g.add_node("keigo_copywriter", nodes.keigo_copywriter)
    g.add_node("critic_gate", nodes.critic_gate)
    g.add_node("hitl_mail_gate", nodes.hitl_mail_gate)
    g.add_node("compliance_guard", nodes.compliance_guard)
    g.add_node("outbound_sender", nodes.outbound_sender)
    g.add_node("wait_response", nodes.wait_response)
    g.add_node("followup_scheduler", nodes.followup_scheduler)
    g.add_node("conversation_handler", nodes.conversation_handler)
    g.add_node("pitch_architect", nodes.pitch_architect)
    g.add_node("hitl_proposal_gate", nodes.hitl_proposal_gate)
    g.add_node("notify_closer", nodes.notify_closer)
    g.add_node("cold_pool", nodes.cold_pool)
    g.add_node("nurture_pool", nodes.nurture_pool)
    g.add_node("archive", nodes.archive)
    g.add_node("human_escalation", nodes.human_escalation)

    g.set_entry_point("ingest_lead")

    # ── Edges ──
    g.add_conditional_edges("ingest_lead", route_ingest, {
        "senses": "senses_structurer",
        "profiler": "profiler",
    })
    g.add_conditional_edges("senses_structurer", route_after_discovery, {
        "profiler": "profiler",
        "cold_pool": "cold_pool",
        "archive": "archive",
        END: END,
    })
    g.add_conditional_edges("profiler", route_after_profiler, {
        "keigo_copywriter": "keigo_copywriter",
        "nurture_pool": "nurture_pool",
        "archive": "archive",
    })
    g.add_edge("keigo_copywriter", "critic_gate")
    g.add_conditional_edges("critic_gate", route_after_critic, {
        "compliance_guard": "compliance_guard",
        "hitl_mail_gate": "hitl_mail_gate",
        "keigo_copywriter": "keigo_copywriter",
        "human_escalation": "human_escalation",
    })
    g.add_conditional_edges("hitl_mail_gate", route_after_hitl_mail, {
        "compliance_guard": "compliance_guard",
        "keigo_copywriter": "keigo_copywriter",
        "human_escalation": "human_escalation",
        "hitl_mail_gate": "hitl_mail_gate",
    })
    g.add_conditional_edges("compliance_guard", route_after_compliance, {
        "outbound_sender": "outbound_sender",
        "human_escalation": "human_escalation",
    })

    interrupt_before = ["hitl_mail_gate"]

    if phase >= 2:
        g.add_edge("outbound_sender", "wait_response")
        g.add_conditional_edges("wait_response", route_after_wait_response, {
            "conversation_handler": "conversation_handler",
            "followup_scheduler": "followup_scheduler",
            "wait_response": "wait_response",
            END: END,
        })
        g.add_edge("followup_scheduler", "keigo_copywriter")
        g.add_conditional_edges("conversation_handler", route_after_conversation, {
            "pitch_architect": "pitch_architect",
            "hitl_mail_gate": "hitl_mail_gate",
            "archive": "archive",
        })
        g.add_edge("pitch_architect", "hitl_proposal_gate")
        g.add_conditional_edges("hitl_proposal_gate", route_after_proposal_hitl, {
            "notify_closer": "notify_closer",
            "pitch_architect": "pitch_architect",
            "hitl_proposal_gate": "hitl_proposal_gate",
        })
        g.add_edge("notify_closer", END)
        interrupt_before += ["hitl_proposal_gate", "wait_response"]
    else:
        # P1: kết thúc sau khi gửi (mock). Các node P2 thành terminal an toàn.
        g.add_edge("outbound_sender", END)
        for terminal in (
            "wait_response",
            "followup_scheduler",
            "conversation_handler",
            "pitch_architect",
            "hitl_proposal_gate",
            "notify_closer",
        ):
            g.add_edge(terminal, END)

    # Side/terminal nodes
    g.add_edge("cold_pool", END)
    g.add_edge("nurture_pool", END)
    g.add_edge("archive", END)
    g.add_edge("human_escalation", END)

    return g.compile(checkpointer=checkpointer, interrupt_before=interrupt_before)
