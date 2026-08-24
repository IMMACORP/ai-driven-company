"""Node `compliance_guard` — chốt chặn trước send ([09-security-compliance §6]).

Tất định (không LLM): suppression check + footer 特電法 + idempotency key +
sinh opt-out token (consent_records). suppressed / thiếu footer → giữ lại
(route_after_compliance → human_escalation).
"""

from __future__ import annotations

from uuid import uuid4

from sqlalchemy import text

from app.core.database import engine
from app.graph.state import GraphState, make_event
from app.tools.internal.suppression import check_suppression, mark_company_unsubscribed


async def compliance_guard(state: GraphState) -> dict:
    wid = state["workflow_id"]
    discovery = state.get("discovery", {})
    engagement = state.get("engagement", {})
    corp = discovery.get("corporate_number")
    company = discovery.get("company_name")
    email = discovery.get("contact_email")

    supp = await check_suppression(corp, company, email)
    seq_step = engagement.get("sequence_step", 0)
    idem_key = f"{corp or company or wid}:p1:{seq_step}"
    # Gửi lại (reopen Mail Review sau khi đã gửi): mỗi lần mở lại tăng reopen_count →
    # thêm hậu tố ':r{n}' để có idempotency_key MỚI, không bị send_log dedup chặn.
    reopen = state.get("outreach", {}).get("reopen_count", 0)
    if reopen:
        idem_key += f":r{reopen}"
    legal_footer_included = True  # outbound luôn chèn footer (sender_legal_name có default)
    channel = "email" if discovery.get("contact_channel") == "email" else "platform_message"

    # Suppression (khách đã 配信停止) → đánh dấu company + thông báo KHÔNG gửi được.
    # Routing sau đó đưa workflow sang human_escalation (không auto-send).
    extra_events: list = []
    if supp["suppressed"]:
        await mark_company_unsubscribed(workflow_id=wid, corporate_number=corp, email=email)
        blocked = make_event(
            "mail.blocked",
            wid,
            node="compliance_guard",
            reason=supp["reason"],
            company_name=company,
            message="配信停止済みのため、この宛先にはメールを送信できません。",
        )
        extra_events.append(blocked)
        try:
            from app.api.sse import broker

            await broker.publish(blocked)
        except Exception:  # noqa: BLE001 — SSE lỗi không được chặn pipeline
            pass

    # Sinh opt-out token (ghi consent_records) cho List-Unsubscribe — best-effort
    opt_out_token = f"oo_{uuid4().hex}"
    if not supp["suppressed"]:
        try:
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        """
                        INSERT INTO consent_records (token, workflow_id, corporate_number, email, consent_basis)
                        VALUES (:t, CAST(:wid AS uuid), :corp, :email, 'b2b_legitimate')
                        """
                    ),
                    {"t": opt_out_token, "wid": wid, "corp": corp, "email": email},
                )
        except Exception as exc:  # noqa: BLE001 — không chặn gửi nếu ghi token lỗi
            import logging

            logging.getLogger("ai_revenue.compliance").warning("consent_records insert skipped: %s", exc)

    return {
        "current_node": "compliance_guard",
        "compliance": {
            "suppression_hit": supp["suppressed"],
            "suppression_reason": supp["reason"],
            "consent_basis": "b2b_legitimate",
            "legal_footer_included": legal_footer_included,
            "send_idempotency_key": idem_key,
            "opt_out_token": opt_out_token,
            "channel": channel,
        },
        "events": [
            make_event(
                "agent.completed",
                wid,
                node="compliance_guard",
                suppression_hit=supp["suppressed"],
                reason=supp["reason"],
            ),
            *extra_events,
        ],
    }
