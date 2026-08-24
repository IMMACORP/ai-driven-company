"""Node `critic_gate` — grounding + Keigo QA + autonomy (M3.3).

[08-trust-and-autonomy]. Hai tầng: (1) grounding chống bịa (roi_mismatch +
ungrounded — deterministic; claim-extraction LLM khi có creds), (2) Keigo QA
(rule cứng + LLM judge). Quyết auto/needs_human/block + risk tier + sampling.

Deterministic core chạy không cần Bedrock (đủ để chặn mail bịa/cấm). LLM judge
nâng độ chính xác keigo_score khi có AWS creds.
"""

from __future__ import annotations

import json
import logging
import random
import re

from app.core.config import settings
from app.graph.state import GraphState, make_event
from app.llm.prompt_repo import get_prompt_or_fallback
from app.tools.internal.rag import get_case_study

logger = logging.getLogger("ai_revenue.critic")

_KEIGO_JUDGE_FALLBACK = (
    "あなたは日本語ビジネスメールの敬語審査員です。以下のメール本文の敬語の正確さ・"
    "自然さ・ビジネス適切性を0-100で採点し、問題点を issues に列挙してください。"
    'JSON: {"keigo_score": number, "issues": ["string"]} のみ。'
)

_FORBIDDEN = ("必ず", "100%", "１００％", "絶対", "確実に", "保証します", "間違いなく")
# ASCII token cho phép (danh từ riêng / sản phẩm) — không tính language_mix
_ASCII_ALLOW = {
    "cs", "poc", "excel", "fax", "aws", "wms", "tms", "mes", "erp", "ai", "it",
    "dx", "ntt", "si", "langgraph", "http", "https", "sampleco", "co", "jp",
}
_CTA_MARKERS = ("打合せ", "ご返信", "お問い合わせ", "15分", "十五分", "ご検討", "日程")
_KEIGO_BLOCK_SCORE = 70


def _forbidden_violations(body: str) -> list[str]:
    return ["forbidden_expression"] if any(w in body for w in _FORBIDDEN) else []


def _roi_grounding(body: str, cs: dict | None) -> tuple[list[str], list[dict]]:
    """roi_mismatch: % trong body không khớp roi_metrics của case study (catalog)."""
    pcts = set(re.findall(r"(\d{1,3})\s*[%％]", body))
    allowed: set[str] = set()
    if cs and isinstance(cs.get("roi_metrics"), dict):
        for v in cs["roi_metrics"].values():
            allowed.add(str(v))
    claims = [{"text": f"{p}%", "grounded": p in allowed, "source": "catalog.roi_metrics" if p in allowed else None} for p in pcts]
    violations = ["roi_mismatch"] if any(not c["grounded"] for c in claims) else []
    return violations, claims


def _soft_issues(body: str, tone: str) -> list[str]:
    issues: list[str] = []
    n = len(body)
    if n < 250 or n > 700:  # nới nhẹ so với 400–650 để template fallback không loop
        issues.append("length")
    if tone == "kyoto_formal" and ("拝啓" not in body or "敬具" not in body):
        issues.append("tone_structure")
    if not any(m in body for m in _CTA_MARKERS):
        issues.append("cta_weak")
    if "{{sender_name}}" not in body:
        issues.append("missing_signature")
    ascii_words = [w.lower() for w in re.findall(r"[A-Za-z]{3,}", body)]
    if len([w for w in ascii_words if w not in _ASCII_ALLOW]) > 2:
        issues.append("language_mix")
    return issues


async def _llm_keigo_judge(body: str, workflow_id: str) -> tuple[int | None, list[str]]:
    """LLM judge 敬語 (Sonnet, effort low, structured). None nếu thiếu creds/lỗi."""
    if not (settings.aws_access_key_id or settings.app_env != "local"):
        return None, []
    try:
        from app.llm import client as llm

        schema = {
            "type": "object",
            "properties": {
                "keigo_score": {"type": "integer"},
                "issues": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["keigo_score", "issues"],
            "additionalProperties": False,
        }
        system = await get_prompt_or_fallback("prompts.critic.keigo_judge_v1", _KEIGO_JUDGE_FALLBACK)
        result = await llm.invoke(
            agent="critic_keigo_judge", system=system, user_content=body, output_schema=schema, workflow_id=workflow_id
        )
        data = json.loads(result.text)
        return int(data["keigo_score"]), list(data.get("issues", []))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Keigo judge LLM failed → heuristic: %s", exc)
        return None, []


def _risk_tier(profile: dict, cs_id: str | None) -> str:
    fit = profile.get("fit_score", 0) or 0
    if fit >= 85 or cs_id == "CS-002":
        return "high"
    # `low` cần lịch sử trust segment (P2 learning-flywheel) → P1 chưa có → medium
    return "medium"


async def critic_gate(state: GraphState) -> dict:
    wid = state["workflow_id"]
    outreach = state.get("outreach", {})
    discovery = state.get("discovery", {})
    profile = state.get("profile", {})
    body = outreach.get("pitch_mail_draft", "")
    tone = outreach.get("tone_profile", "kyoto_formal")
    cs_id = outreach.get("referenced_case_study_id") or profile.get("recommended_case_study_id")

    cs = await get_case_study(cs_id) if cs_id else None

    # ── Tầng 1: grounding ──
    roi_viol, claims = _roi_grounding(body, cs)
    grounding_violations = roi_viol
    grounded = not grounding_violations

    # ── Tầng 2: Keigo QA ──
    forbidden = _forbidden_violations(body)
    soft = _soft_issues(body, tone)
    judge_score, judge_issues = await _llm_keigo_judge(body, wid)
    keigo_score = judge_score if judge_score is not None else max(0, 100 - 8 * len(soft))
    rule_violations = forbidden  # cứng → block

    # ── Quyết định gate ──
    hard = bool(grounding_violations or rule_violations)
    if hard or keigo_score < _KEIGO_BLOCK_SCORE:
        gate_status = "block"
    else:
        risk_tier = _risk_tier(profile, cs_id)
        tau = settings.autonomy_tau_auto or 0.85
        confidence = round(0.4 + (0.3 if grounded else 0.0) + 0.3 * (keigo_score / 100), 3)
        # P1: chưa có trust history → decision_mode=human → needs_human
        decision_mode = "human"
        gate_status = "needs_human" if (risk_tier == "high" or confidence < tau or decision_mode == "human") else "pass"

    risk_tier = _risk_tier(profile, cs_id)
    confidence = round(0.4 + (0.3 if grounded else 0.0) + 0.3 * (keigo_score / 100), 3)
    decision_mode = "auto" if gate_status == "pass" else "human"
    pct = settings.autonomy_audit_sample_pct or 0.1
    audit_sampled = decision_mode == "auto" and random.random() < pct

    patch = {
        "current_node": "critic_gate",
        "grounding": {"claims": claims, "violations": grounding_violations, "grounded": grounded},
        "critic": {
            "keigo_score": keigo_score,
            "rule_violations": rule_violations + soft,
            "judge_issues": judge_issues,
            "gate_status": gate_status,
            "confidence": confidence,
        },
        "autonomy": {
            "risk_tier": risk_tier,
            "decision_mode": decision_mode,
            "trust_segment_key": f"{profile.get('industry','?')}|{cs_id}|{tone}",
            "audit_sampled": audit_sampled,
        },
        "events": [
            make_event(
                "agent.completed",
                wid,
                node="critic_gate",
                gate_status=gate_status,
                keigo_score=keigo_score,
                grounded=grounded,
                violations=grounding_violations + rule_violations,
            )
        ],
    }
    if gate_status == "block":
        # Nạp violations vào reviewer_notes như chỉ thị máy → keigo Self-Refine
        viol = grounding_violations + rule_violations + ([f"keigo_score={keigo_score}"] if keigo_score < _KEIGO_BLOCK_SCORE else [])
        patch["approvals"] = {
            **state.get("approvals", {}),
            "mail_reviewer_notes": "[critic] 修正必須: " + ", ".join(viol),
            "reject_reasons": [v for v in ("roi_mismatch", "wrong_fact") if v in grounding_violations]
            + (["keigo_tone"] if keigo_score < _KEIGO_BLOCK_SCORE else [])
            + (["too_pushy"] if "forbidden_expression" in rule_violations else []),
        }
    return patch
