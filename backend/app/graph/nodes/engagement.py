"""Engagement nodes (M5): followup_scheduler + conversation_handler (SDR).

[09-engagement-engine]. followup_scheduler: tăng step + góc tiếp cận (lịch +
touches do outbound ghi). conversation_handler: classify intent (đa nhãn,
deterministic + LLM khi có creds) → draft reply (qua Critic Gate/HITL) + booking.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.graph.sequence import MAX_TOUCHES, SEQUENCE_ID, angle_for
from app.graph.state import GraphState, make_event, now_iso
from app.llm.prompt_repo import get_prompt_or_fallback
from app.tools.internal.smtp_sender import apply_signature

logger = logging.getLogger("ai_revenue.engagement")

# ── Intent taxonomy (đa nhãn) — keyword deterministic ──
_INTENT_KW: dict[str, tuple[str, ...]] = {
    "pricing_question": ("料金", "価格", "見積", "いくら", "コスト", "費用", "price"),
    "interested": ("興味", "詳細を", "ぜひ", "お願いします", "話を聞", "提案を", "前向き"),
    "request_info": ("資料", "詳しく", "教えてください", "情報を"),
    "objection": ("高い", "予算が", "難しい", "必要ない", "他社"),
    "not_now": ("今は", "時期", "後で", "また今度"),
    "wrong_person": ("担当ではない", "部署が違", "担当者は"),
    "referral": ("紹介", "ご紹介"),
    "decline": ("不要", "お断り", "結構です", "興味ありません", "見送"),
    "ooo_autoreply": ("自動応答", "不在", "out of office"),
}
_SENSITIVE = {"pricing_question", "objection"}  # luôn cần người ([09 Safety])

_CLASSIFY_FALLBACK = (
    "顧客返信の意図を多ラベルで分類。候補: "
    + ", ".join(_INTENT_KW)
    + '。JSON: {"intent": ["string"]} のみ。'
)
_REPLY_FALLBACK = (
    "顧客返信に対する Keigo 返信メール本文を作成。です・ます調。"
    "署名末尾は {{sender_name}}。ROI 捏造禁止。"
    'JSON: {"reply_body": "string"} のみ。'
)


def _llm_available() -> bool:
    return bool(settings.aws_access_key_id) or settings.app_env != "local"


def _classify(text: str) -> list[str]:
    found = [intent for intent, kws in _INTENT_KW.items() if any(k in text for k in kws)]
    return found or ["request_info"]


def _propose_slots() -> list[str]:
    base = datetime.now(timezone.utc) + timedelta(days=2)
    return [(base + timedelta(days=d)).replace(hour=5, minute=0, second=0, microsecond=0).isoformat() for d in (0, 1, 2)]


async def followup_scheduler(state: GraphState) -> dict:
    wid = state["workflow_id"]
    eng = dict(state.get("engagement", {}))
    eng["sequence_id"] = eng.get("sequence_id", SEQUENCE_ID)
    eng["max_touches"] = eng.get("max_touches", MAX_TOUCHES)
    eng["sequence_step"] = eng.get("sequence_step", 1) + 1  # chuẩn bị touch kế
    eng["angle"] = angle_for(eng["sequence_step"])
    return {
        "current_node": "followup_scheduler",
        "pipeline_status": "nurturing_followup",
        "engagement": eng,
        "events": [make_event("agent.completed", wid, node="followup_scheduler", step=eng["sequence_step"], angle=eng["angle"])],
    }


async def _llm_classify(text: str, workflow_id: str) -> list[str] | None:
    if not _llm_available():
        return None
    try:
        from app.llm import client as llm

        schema = {"type": "object", "properties": {"intent": {"type": "array", "items": {"type": "string"}}},
                  "required": ["intent"], "additionalProperties": False}
        system = await get_prompt_or_fallback("prompts.sdr.classify_v1", _CLASSIFY_FALLBACK)
        r = await llm.invoke(
            agent="sdr_classify", system=system, user_content=text, output_schema=schema, workflow_id=workflow_id
        )
        return json.loads(r.text).get("intent") or None
    except Exception as exc:  # noqa: BLE001
        logger.warning("SDR classify LLM failed → keyword: %s", exc)
        return None


def _draft_reply(intents: list[str], company: str) -> str:
    if _SENSITIVE & set(intents):
        return (f"{company} ご担当者様\n\nお問い合わせありがとうございます。料金・ご契約に関する詳細は"
                "担当者よりご案内いたします。オンラインにて15分ほどお時間を頂戴できますでしょうか。\n\n{{sender_name}}")
    if "interested" in intents:
        return (f"{company} ご担当者様\n\nご関心をお寄せいただき誠にありがとうございます。"
                "下記候補よりご都合のよい日時をお知らせください。\n\n{{sender_name}}")
    return (f"{company} ご担当者様\n\nご返信ありがとうございます。ご不明点があればお気軽にお知らせください。\n\n{{sender_name}}")


async def _llm_draft_reply(
    intents: list[str],
    company: str,
    customer_text: str,
    proposed_slots: list[str],
    workflow_id: str,
) -> str | None:
    if not _llm_available():
        return None
    try:
        from app.llm import client as llm

        schema = {
            "type": "object",
            "properties": {"reply_body": {"type": "string"}},
            "required": ["reply_body"],
            "additionalProperties": False,
        }
        system = await get_prompt_or_fallback("prompts.sdr.reply_v1", _REPLY_FALLBACK)
        user = json.dumps(
            {
                "company_name": company,
                "intents": intents,
                "customer_message": customer_text,
                "proposed_slots": proposed_slots,
            },
            ensure_ascii=False,
        )
        r = await llm.invoke(
            agent="sdr_reply", system=system, user_content=user, output_schema=schema, workflow_id=workflow_id
        )
        body = json.loads(r.text).get("reply_body")
        return body if isinstance(body, str) and body.strip() else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("SDR reply LLM failed → template: %s", exc)
        return None


async def conversation_handler(state: GraphState) -> dict:
    wid = state["workflow_id"]
    conv = dict(state.get("conversation", {}))
    thread = list(conv.get("thread", []))
    company = state.get("discovery", {}).get("company_name", "御社")

    last_customer = next((t.get("text", "") for t in reversed(thread) if t.get("role") == "customer"), "")
    intents = await _llm_classify(last_customer, wid) or _classify(last_customer)
    conv["intent"] = intents
    conv["objections"] = [i for i in intents if i == "objection"]

    if "interested" in intents and not (_SENSITIVE & set(intents)):
        conv["proposed_slots"] = _propose_slots()
        conv["booking_status"] = "proposed"
    else:
        conv.setdefault("booking_status", "none")
        conv.setdefault("proposed_slots", [])

    slots = conv.get("proposed_slots") or []
    reply = (
        await _llm_draft_reply(intents, company, last_customer, slots, wid)
        or _draft_reply(intents, company)
    )
    conv["thread"] = thread + [{"role": "sdr", "text": reply, "at": now_iso()}]

    return {
        "current_node": "conversation_handler",
        "conversation": conv,
        # reply draft tái dùng outreach để qua critic_gate/HITL nếu route về hitl
        "outreach": {**state.get("outreach", {}), "pitch_mail_draft": await apply_signature(reply), "revision_count": 0},
        "approvals": {**state.get("approvals", {}), "mail_status": "pending"},
        "events": [make_event("agent.completed", wid, node="conversation_handler", intent=intents, booking=conv["booking_status"])],
    }
