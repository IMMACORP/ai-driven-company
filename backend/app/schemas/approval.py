"""Pydantic schemas cho Approvals API (HITL) — mirror 06 § Approvals."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

RejectReason = Literal[
    "wrong_fact", "roi_overclaim", "keigo_tone", "wrong_case_study",
    "cta_weak", "too_pushy", "length", "personalization_shallow", "other",
]


class EditedContent(BaseModel):
    subject_line: str | None = None
    pitch_mail_draft: str | None = None
    contact_email: str | None = None  # reviewer sửa địa chỉ gửi tới thực tế


class ApprovalSubmitRequest(BaseModel):
    approval_type: Literal["mail", "proposal"] = "mail"
    decision: Literal["approved", "rejected", "edited"]
    reviewer_notes: str | None = None
    mail_reviewer_notes: str | None = None
    reject_reasons: list[RejectReason] | None = None
    edited_content: EditedContent | None = None
    approval_version: int | None = None


class ApprovalSubmitResponse(BaseModel):
    workflow_id: str
    status: str
    next_node: str | None = None
    pipeline_status: str | None = None
    approval_type: str
    decision: str
    # Việc nền vừa được khởi động: 'rewriting' (AI viết lại) | 'sending' (đang gửi).
    processing_status: str | None = None
