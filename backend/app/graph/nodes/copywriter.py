"""Node `keigo_copywriter` — Keigo thật (RAG + tone + Self-Refine), M3.2.

[03-agent-prompts § Keigo]. Gọi Bedrock (Opus, effort medium) với system =
prompt_repo + tone appendix + Case Study (RAG), structured output ép JSON.
Self-Refine: reviewer_notes → revision_count++ và prepend hướng dẫn sửa.

**Graceful fallback:** thiếu Bedrock creds (local) → dùng template stub để
Demo #1/#2 vẫn chạy. Có AWS creds → tự động dùng LLM thật.
"""

from __future__ import annotations

import json
import logging

from app.core.config import settings
from app.graph.state import GraphState, make_event
from app.llm import client as llm
from app.llm.prompt_repo import get_prompt, get_prompt_or_fallback
from app.tools.internal.rag import get_case_study, pick_case_study, rag_search_case_studies
from app.tools.internal.smtp_sender import apply_signature, split_signature_section

logger = logging.getLogger("ai_revenue.keigo")

_FOLLOWUP_FALLBACK = (
    "フォローアップメール: 前回と同じ内容を繰り返さない。angle に沿った短い追記。"
    "です・ます調。CTA は1つ。無償PoC を維持。"
)

_OUTREACH_SCHEMA = {
    "type": "object",
    "properties": {
        "subject_line": {"type": "string"},
        "pitch_mail_draft": {"type": "string"},
        "tone_profile": {"type": "string", "enum": ["kyoto_formal", "tokyo_pragmatic"]},
        "referenced_case_study_id": {"type": "string", "enum": ["CS-001", "CS-002", "CS-003", "CS-004"]},
        "copywriter_rationale": {"type": "string"},
    },
    "required": [
        "subject_line",
        "pitch_mail_draft",
        "tone_profile",
        "referenced_case_study_id",
        "copywriter_rationale",
    ],
    "additionalProperties": False,
}


def _llm_available() -> bool:
    """Heuristic: có key (local) hoặc chạy prod (IAM role) → thử LLM; else template."""
    return bool(settings.aws_access_key_id) or settings.app_env != "local"


def _template_outreach(state: GraphState, cs_id: str, tone: str, revision: int, notes: str | None) -> dict:
    discovery = state.get("discovery", {})
    company = discovery.get("company_name", "御社")
    pains = "、".join(discovery.get("pain_points_raw", [])) or "業務効率化"
    sender = settings.resolved_sender_name
    body = (
        f"{company} ご担当者様\n\n"
        f"突然のご連絡失礼いたします。{settings.sender_legal_name}の{sender}と申します。\n"
        f"貴社の「{pains}」に関し、導入実績（{cs_id}）をもとに無償PoC（1週間）をご提案できればと存じます。\n\n"
        + (f"（改訂メモ反映: {notes}）\n\n" if notes else "")
        + "ご検討のほど、よろしくお願い申し上げます。\n\n敬具\n\n{{sender_name}}"
    )
    return {
        "subject_line": f"{pains}のご相談について（{company}様・ご参考）",
        "pitch_mail_draft": body,
        "tone_profile": tone,
        "referenced_case_study_id": cs_id,
        "copywriter_rationale": f"[template] case study {cs_id}, pain: {pains}",
        "revision_count": revision,
    }


async def _build_system(tone: str, cs: dict | None, rag_chunks: list[dict], *, fu_step: int = 1) -> str:
    # Section `## 署名` trong prompt là DỮ LIỆU chữ ký (hệ thống tự gắn sau) — cắt khỏi
    # system prompt để LLM không tự viết lại chữ ký vào thân mail.
    base, _sig = split_signature_section(await get_prompt("prompts.keigo.system_v1"))
    tone_key = "prompts.keigo.tone_kyoto" if tone == "kyoto_formal" else "prompts.keigo.tone_tokyo"
    tone_appendix = await get_prompt(tone_key)
    followup_block = ""
    if fu_step > 1:
        fu = await get_prompt_or_fallback("prompts.followup.gen_v1", _FOLLOWUP_FALLBACK)
        followup_block = f"\n\n## Follow-up touch {fu_step}\n{fu}\n"
    cs_text = ""
    if cs:
        cs_text = (
            f"\n\n## 参照 Case Study（{cs['id']}：{cs['title_ja']}）\n"
            f"- hook: {cs['hook_message']}\n- 提案: {cs['solution_summary']}\n"
            f"- ROI: {json.dumps(cs['roi_metrics'], ensure_ascii=False)}\n- PoC: {cs['poc_hook']}\n"
            f"- Keigo hook: {cs['keigo_hook']}\n"
        )
    if rag_chunks:
        cs_text += "\n## RAG chunks\n" + "\n".join(f"- {c['content']}" for c in rag_chunks[:3])
    rules = (
        f"\n\n## 必須\n- 送信元: {settings.sender_legal_name}。"
        "- 本文は結び（敬具 / よろしくお願い申し上げます）で終える。"
        "**署名（氏名・部署・区切り線）は書かない** — システムが固定署名を自動付加する。\n"
        "- ROI 数値は上記 Catalog 記載のみ使用。捏造禁止。CTA は1つ。\n"
        "- 無償PoC を提案。です・ます調 + 社名+様。\n"
        "- 出力は outreach の各フィールド（subject_line/pitch_mail_draft/tone_profile/"
        "referenced_case_study_id/copywriter_rationale）のJSONのみ。"
    )
    return f"{base}{tone_appendix and chr(10) + tone_appendix}{followup_block}{cs_text}{rules}"


def _build_user(state: GraphState, tone: str, revision: int, notes: str | None) -> str:
    discovery = state.get("discovery", {})
    profile = state.get("profile", {})
    prev = state.get("outreach", {})
    parts = [
        f"会社名: {discovery.get('company_name')}",
        f"投稿ニーズ: {discovery.get('posted_need') or '不明'}",
        f"Pain points: {discovery.get('pain_points_raw', [])}",
        f"プロファイル: {json.dumps(profile, ensure_ascii=False)}",
        f"tone_profile: {tone}",
        f"revision_count: {revision}",
    ]
    if notes:
        parts.append(
            "\n## HITL Rejection — 修正必須\n"
            f"reviewer_notes: {notes}\n"
            f"previous_draft: {prev.get('pitch_mail_draft', '')}\n"
            "上記指摘をすべて反映した改訂版を作成。変更点を copywriter_rationale に記載。"
        )
    parts.append("\n上記に基づき初回アウトバウンドメールを作成してください。")
    return "\n".join(parts)


async def keigo_copywriter(state: GraphState) -> dict:
    wid = state["workflow_id"]
    discovery = state.get("discovery", {})
    profile = state.get("profile", {})
    approvals = state.get("approvals", {})
    prev = state.get("outreach", {})

    revision = prev.get("revision_count", 0)
    notes = approvals.get("mail_reviewer_notes")
    if notes:
        revision += 1  # Self-Refine

    cs_id = profile.get("recommended_case_study_id") or pick_case_study(discovery.get("pain_points_raw", []))
    tone = prev.get("tone_profile") or ("tokyo_pragmatic" if cs_id in ("CS-002", "CS-004") else "kyoto_formal")

    # Follow-up: step>1 → đổi góc tiếp cận (không lặp nội dung) ([09 §A])
    eng = state.get("engagement", {})
    fu_step = eng.get("sequence_step", 1)
    fu_angle = eng.get("angle") if fu_step > 1 else None
    if fu_angle:
        notes = f"フォローアップ{fu_step}回目（角度: {fu_angle}）。{notes or ''}"

    used_llm = False
    outreach: dict
    if _llm_available():
        try:
            cs = await get_case_study(cs_id)
            rag = await rag_search_case_studies(
                query=" ".join(discovery.get("pain_points_raw", [])) or "業務効率化",
                pain_keywords=discovery.get("pain_points_raw", []),
                filter_case_study_id=cs_id,
            )
            system = await _build_system(tone, cs, rag["chunks"], fu_step=fu_step)
            user = _build_user(state, tone, revision, notes)
            result = await llm.invoke(
                agent="keigo_copywriter",
                system=system,
                user_content=user,
                output_schema=_OUTREACH_SCHEMA,
                workflow_id=wid,
            )
            data = json.loads(result.text)
            outreach = {
                "subject_line": data["subject_line"],
                "pitch_mail_draft": data["pitch_mail_draft"],
                "tone_profile": data.get("tone_profile", tone),
                "referenced_case_study_id": data.get("referenced_case_study_id", cs_id),
                "copywriter_rationale": data.get("copywriter_rationale", ""),
                "revision_count": revision,
            }
            used_llm = True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Keigo LLM failed → template fallback: %s", exc)
            outreach = _template_outreach(state, cs_id, tone, revision, notes)
    else:
        outreach = _template_outreach(state, cs_id, tone, revision, notes)

    # Chữ ký (Prompt Master § 署名) — thay cho phần signature LLM/template tự sinh.
    outreach["pitch_mail_draft"] = await apply_signature(outreach.get("pitch_mail_draft", ""))

    return {
        "current_node": "keigo_copywriter",
        "pipeline_status": "drafted",
        "outreach": outreach,
        "approvals": {**approvals, "mail_status": "pending"},
        "events": [
            make_event("agent.completed", wid, node="keigo_copywriter", revision=revision, llm=used_llm)
        ],
    }
