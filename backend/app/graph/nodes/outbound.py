"""Node `outbound_sender` — gửi SMTP Titan (idempotent) hoặc đánh dấu form (M4.2).

- `contact_channel=email` → `send_outbound_email` (Titan SMTP thật; idempotent
  qua send_log). Footer + List-Unsubscribe đã trong sender.
- `contact_channel=form` → `delivery=manual_form_required` (không auto-SMTP).
`pipeline_status=sent`; emit workflow.completed (P1 kết thúc tại đây).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.graph.sequence import MAX_TOUCHES, SEQUENCE_ID, delay_days_to
from app.graph.state import GraphState, make_event, now_iso
from app.tools.internal.smtp_sender import send_outbound_email


def _resolve_recipient(discovery: dict, outreach: dict) -> str | None:
    """Địa chỉ gửi thực tế. Ưu tiên override reviewer chọn ở màn duyệt
    (`outreach.send_to_email`); nếu không có: cờ demo → DEMO_CONTACT_EMAIL,
    ngược lại → email người nhận đã đăng ký."""
    override = (outreach.get("send_to_email") or "").strip()
    if override:
        return override
    if settings.demo_force_contact_email and settings.demo_contact_email:
        return settings.demo_contact_email
    return discovery.get("contact_email")


def _track_touch(state: GraphState, message_id: str | None) -> dict:
    """Ghi touch vào engagement + lịch next_followup_at ([09 §A])."""
    eng = dict(state.get("engagement", {}))
    step = eng.get("sequence_step", 1)
    eng.setdefault("sequence_id", SEQUENCE_ID)
    eng.setdefault("max_touches", MAX_TOUCHES)
    eng["sequence_step"] = step
    touches = list(eng.get("touches", []))
    touches.append({"step": step, "channel": "email", "sent_at": now_iso(), "message_id": message_id})
    eng["touches"] = touches
    if step < MAX_TOUCHES:
        nxt = datetime.now(timezone.utc) + timedelta(days=delay_days_to(step + 1))
        eng["next_followup_at"] = nxt.isoformat()
    else:
        eng["next_followup_at"] = None
        eng["stop_reason"] = "max_reached"
    return eng


async def outbound_sender(state: GraphState) -> dict:
    wid = state["workflow_id"]
    discovery = state.get("discovery", {})
    outreach = state.get("outreach", {})
    compliance = state.get("compliance", {})
    channel = discovery.get("contact_channel", "email")

    if channel == "form" or not discovery.get("contact_email"):
        execution = {
            "sent_at": now_iso(),
            "channel": "email",
            "message_id": None,
            "delivery": "manual_form_required",
            "homepage_url": discovery.get("homepage_url"),
            "customer_response": "no_reply",
            "send_error": None,
        }
        events = [
            make_event("agent.completed", wid, node="outbound_sender", delivery="manual_form_required"),
            make_event("workflow.completed", wid, node="outbound_sender", pipeline_status="sent"),
        ]
        return {
            "current_node": "outbound_sender", "pipeline_status": "sent", "execution": execution,
            "engagement": _track_touch(state, None), "events": events,
        }

    result = await send_outbound_email(
        to_email=_resolve_recipient(discovery, outreach) or discovery["contact_email"],
        subject=outreach.get("subject_line") or "",
        body=outreach.get("pitch_mail_draft") or "",
        workflow_id=wid,
        corporate_number=discovery.get("corporate_number"),
        idempotency_key=compliance.get("send_idempotency_key") or f"{wid}:p1:0",
        opt_out_token=compliance.get("opt_out_token") or "",
    )
    if result["sent_real"]:
        delivery = "smtp_real"
    elif result.get("deduped"):
        delivery = "deduped"
    elif result.get("error"):
        delivery = "smtp_error"
    else:
        delivery = "smtp_mock"
    execution = {
        "sent_at": now_iso(),
        "channel": "email",
        "message_id": result["message_id"],
        "delivery": delivery,
        "customer_response": "no_reply",
        "send_error": result.get("error"),
    }
    return {
        "current_node": "outbound_sender",
        "pipeline_status": "sent",
        "execution": execution,
        "engagement": _track_touch(state, result["message_id"]),
        "events": [
            make_event("agent.completed", wid, node="outbound_sender", delivery=delivery, message_id=result["message_id"]),
            make_event("workflow.completed", wid, node="outbound_sender", pipeline_status="sent"),
        ],
    }
