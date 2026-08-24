"""M1 — graph flow: seed → pause @ hitl_mail_gate → approve → sent → END.

Dùng MemorySaver (không cần Postgres) để kiểm logic graph + interrupt/resume.
"""

import uuid

import pytest
from langgraph.checkpoint.memory import MemorySaver

from app.graph.graph import build_outbound_graph


def _seed_state(wid: str) -> dict:
    return {
        "workflow_id": wid,
        "thread_id": wid,
        "mode": "from_profile_seed",
        "discovery": {
            "source_platform": "manual",
            "raw_lead_id": "MANUAL-001",
            "company_name": "株式会社小笠原製作所",
            "contact_channel": "email",
            "contact_email": "demo.recipient@example.com",
            "pain_points_raw": ["FAX→Excel", "入力ミス"],
            "lead_temperature": "hot",
        },
        "profile_seed": {
            "industry": "製造業",
            "fit_score": 82,
            "recommended_case_study_id": "CS-003",
            "recommended_package": "老舗中小企業の業務自動化",
        },
        "events": [],
        "errors": [],
    }


@pytest.mark.asyncio
async def test_seed_pauses_at_hitl_then_approve_sends():
    graph = build_outbound_graph(MemorySaver(), phase=1)
    wid = str(uuid.uuid4())
    config = {"configurable": {"thread_id": wid}}

    # 1) Seed → graph chạy tới interrupt trước hitl_mail_gate
    await graph.ainvoke(_seed_state(wid), config)
    snap = await graph.aget_state(config)
    assert snap.next == ("hitl_mail_gate",)
    assert snap.values["pipeline_status"] == "drafted"
    assert snap.values["outreach"]["subject_line"]
    assert snap.values["profile"]["fit_score"] == 82

    # 2) Approve → resume → outbound mock send → END
    approvals = {**snap.values.get("approvals", {}), "mail_status": "approved"}
    await graph.aupdate_state(config, {"approvals": approvals})
    await graph.ainvoke(None, config)

    snap2 = await graph.aget_state(config)
    assert snap2.next == ()  # END
    assert snap2.values["pipeline_status"] == "sent"
    assert snap2.values["execution"]["delivery"] == "smtp_mock"
    assert snap2.values["execution"]["message_id"]
    assert snap2.values["execution"]["message_id"].startswith("<")


@pytest.mark.asyncio
async def test_reject_loops_back_to_copywriter():
    graph = build_outbound_graph(MemorySaver(), phase=1)
    wid = str(uuid.uuid4())
    config = {"configurable": {"thread_id": wid}}

    await graph.ainvoke(_seed_state(wid), config)
    snap = await graph.aget_state(config)
    rev_before = snap.values["outreach"]["revision_count"]

    approvals = {
        **snap.values.get("approvals", {}),
        "mail_status": "rejected",
        "mail_reviewer_notes": "PoC期間を1週間と明記",
    }
    await graph.aupdate_state(config, {"approvals": approvals})
    await graph.ainvoke(None, config)

    snap2 = await graph.aget_state(config)
    # Self-Refine: quay lại keigo → critic → pause lại ở hitl, revision +1
    assert snap2.next == ("hitl_mail_gate",)
    assert snap2.values["outreach"]["revision_count"] == rev_before + 1
