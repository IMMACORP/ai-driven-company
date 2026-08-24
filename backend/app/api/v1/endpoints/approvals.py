"""Approvals API (HITL) — queue + submit quyết định & resume graph.

[06-agent-api-contract.md § Approvals API] · [UI/02-approvals-hitl.md].
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from app.core.database import engine
from app.schemas.approval import ApprovalSubmitRequest, ApprovalSubmitResponse
from app.services.workflow_service import service

router = APIRouter(prefix="/approvals", tags=["approvals"])


def _first_email(*candidates: str | None) -> str | None:
    """Email đầu tiên có thật (bỏ None/chuỗi rỗng) trong danh sách ưu tiên."""
    for c in candidates:
        s = (c or "").strip()
        if s:
            return s
    return None


@router.get("")
async def list_approvals(type: str | None = None, status: str = "pending"):
    where = ["w.archived_at IS NULL", "w.pending_approval_type IS NOT NULL"]
    params: dict = {}
    if status == "pending":
        where.append("w.pipeline_status = 'pending_approval'")
    if type:
        where.append("w.pending_approval_type = CAST(:atype AS approval_type)")
        params["atype"] = type
    clause = " AND ".join(where)

    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    f"""
                    SELECT w.workflow_id, w.company_name, w.pending_approval_type,
                           w.fit_score, w.state_snapshot, w.updated_at,
                           w.processing_status, w.processing_started_at, w.processing_error,
                           c.contact_email AS company_email
                    FROM workflows w
                    LEFT JOIN companies c ON c.company_id = w.company_id
                    WHERE {clause}
                    ORDER BY w.updated_at ASC
                    """
                ),
                params,
            )
        ).mappings().all()

    data = []
    for r in rows:
        snap = r["state_snapshot"] or {}
        outreach = snap.get("outreach", {})
        profile = snap.get("profile", {})
        discovery = snap.get("discovery", {})
        # Email hiển thị = địa chỉ mail SẼ gửi tới: override của reviewer → email trong
        # discovery của workflow → email công ty (bảng companies).
        contact_email = _first_email(
            outreach.get("send_to_email"), discovery.get("contact_email"), r["company_email"]
        )
        started = r["processing_started_at"]
        data.append(
            {
                "workflow_id": str(r["workflow_id"]),
                "approval_type": r["pending_approval_type"],
                "company_name": r["company_name"],
                "contact_email": contact_email,
                "has_email": contact_email is not None,
                # Việc nền sau khi reviewer bấm duyệt/từ chối: rewriting | sending | failed | None.
                "processing_status": r["processing_status"],
                "processing_started_at": started.isoformat() if started else None,
                "processing_error": r["processing_error"],
                "preview": {
                    "subject_line": outreach.get("subject_line"),
                    "pitch_mail_draft": outreach.get("pitch_mail_draft"),
                    "copywriter_rationale": outreach.get("copywriter_rationale"),
                    "referenced_case_study_id": outreach.get("referenced_case_study_id"),
                },
                "profile_summary": {
                    "industry": profile.get("industry"),
                    "fit_score": profile.get("fit_score"),
                    "pain_points_raw": discovery.get("pain_points_raw", []),
                },
                "revision_count": outreach.get("revision_count", 0),
                "critic": snap.get("critic", {}),
                "grounding": snap.get("grounding", {}),
                "autonomy": snap.get("autonomy", {}),
                "requested_at": r["updated_at"].isoformat(),
            }
        )
    return {"data": data, "meta": {"total": len(data)}}


@router.post("/{workflow_id}", response_model=ApprovalSubmitResponse)
async def submit_approval(workflow_id: str, body: ApprovalSubmitRequest):
    snap = await service.get_state(workflow_id)
    if not snap:
        raise HTTPException(status_code=404, detail={"error": {"code": "WORKFLOW_NOT_FOUND", "message": workflow_id}})

    approvals = dict(snap.get("approvals", {}))
    current_version = approvals.get("approval_version", 1)
    if body.approval_version is not None and body.approval_version != current_version:
        raise HTTPException(
            status_code=409,
            detail={"error": {"code": "APPROVAL_VERSION_CONFLICT", "message": "stale approval_version"}},
        )

    if body.decision == "rejected" and not (body.mail_reviewer_notes or body.reviewer_notes):
        raise HTTPException(
            status_code=422,
            detail={"error": {"code": "INVALID_DECISION", "message": "reviewer_notes bắt buộc khi reject"}},
        )

    patch: dict = {}
    if body.approval_type == "mail":
        approvals["mail_status"] = body.decision
        approvals["approval_version"] = current_version + 1
        if body.decision == "rejected":
            approvals["mail_reviewer_notes"] = body.mail_reviewer_notes or body.reviewer_notes
            approvals["reject_reasons"] = body.reject_reasons or []
        if body.decision in ("approved", "edited") and body.edited_content:
            outreach = dict(snap.get("outreach", {}))
            changed = False
            if body.decision == "edited":
                if body.edited_content.subject_line is not None:
                    outreach["subject_line"] = body.edited_content.subject_line
                    changed = True
                if body.edited_content.pitch_mail_draft is not None:
                    outreach["pitch_mail_draft"] = body.edited_content.pitch_mail_draft
                    changed = True
            # Địa chỉ gửi thực tế reviewer chọn — lưu tách khỏi discovery.contact_email
            # (email đăng ký giữ nguyên cho vùng Context). outbound_sender ưu tiên field này.
            if body.edited_content.contact_email is not None:
                new_to = body.edited_content.contact_email.strip()
                if not new_to:
                    raise HTTPException(
                        status_code=422,
                        detail={"error": {"code": "INVALID_DECISION", "message": "contact_email không được rỗng"}},
                    )
                outreach["send_to_email"] = new_to
                changed = True
            if changed:
                patch["outreach"] = outreach
    else:  # proposal
        approvals["proposal_status"] = body.decision
        approvals["approval_version"] = current_version + 1
        if body.decision == "rejected":
            approvals["proposal_reviewer_notes"] = body.reviewer_notes

    patch["approvals"] = approvals

    # Bất đồng bộ: ghi quyết định + trả 'accepted' ngay; graph (LLM re-gen / gửi SMTP)
    # chạy nền, FE cập nhật qua SSE (hitl.accepted → hitl.resolved). FE không phải chờ quay.
    # `processing` = việc nền đang chạy → workflow được đánh cờ để màn duyệt hiển thị
    # "AI đang viết lại…" / "Đang gửi…" thay vì im lặng đứng ở "chờ duyệt".
    processing = "rewriting" if body.decision == "rejected" else "sending"
    result = await service.resume_with_patch(
        workflow_id, patch, approval_type=body.approval_type, background=True, processing=processing
    )
    return ApprovalSubmitResponse(
        workflow_id=workflow_id,
        status=result["status"],
        next_node=result.get("next_node"),
        pipeline_status=result.get("pipeline_status"),
        approval_type=body.approval_type,
        decision=body.decision,
        processing_status=result.get("processing_status"),
    )
