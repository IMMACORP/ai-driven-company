"""CompanyService — company là thực thể độc lập, 1 company ← nhiều workflows.

- `resolve_and_merge_company(discovery)`: nhận diện 'cùng 1 company' theo
  tên+địa chỉ (identity_key). Trùng → merge override thuộc tính; mới → tạo.
  Chạy ở `create_from_seed` cho MỌI đường tạo workflow (import/scan/tay/demo).
- `sync_company_from_workflow(company_id, values)`: reducer đồng bộ state workflow
  → company sau mỗi lần chạy graph:
    · override (latest-wins): pain/budget/timing/industry/employee/fit/temperature
    · append (idempotent theo workflow_id): activities = mail/offer.

Workflow VẪN duplicate như cũ; company thì không.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text

from app.core.database import engine
from app.tools.internal.normalize import company_identity_key

# INSERT company mới hoặc merge override khi trùng identity_key. Latest-wins nhưng
# chỉ ghi đè khi giá trị mới có nghĩa (text non-empty / int non-null / pains non-empty).
_UPSERT_COMPANY = text(
    """
    INSERT INTO companies (
        company_name, identity_key, corporate_number, address,
        industry, pain_points, budget, timing, employee_count, contact_email
    ) VALUES (
        :name, :key, :corp, :address,
        :industry, CAST(:pains AS jsonb), :budget, :timing, :employee, :email
    )
    ON CONFLICT (identity_key) DO UPDATE SET
        company_name     = COALESCE(NULLIF(EXCLUDED.company_name, ''), companies.company_name),
        corporate_number = COALESCE(NULLIF(EXCLUDED.corporate_number, ''), companies.corporate_number),
        address          = COALESCE(NULLIF(EXCLUDED.address, ''), companies.address),
        industry         = COALESCE(NULLIF(EXCLUDED.industry, ''), companies.industry),
        pain_points      = CASE WHEN jsonb_array_length(EXCLUDED.pain_points) > 0
                                THEN EXCLUDED.pain_points ELSE companies.pain_points END,
        budget           = COALESCE(NULLIF(EXCLUDED.budget, ''), companies.budget),
        timing           = COALESCE(NULLIF(EXCLUDED.timing, ''), companies.timing),
        employee_count   = COALESCE(EXCLUDED.employee_count, companies.employee_count),
        contact_email    = COALESCE(NULLIF(EXCLUDED.contact_email, ''), companies.contact_email)
    RETURNING company_id
    """
)


def _s(v: Any) -> str | None:
    """Chuẩn hóa về str non-empty hoặc None (cho NULLIF trong SQL)."""
    if v is None:
        return None
    s = str(v).strip()
    return s or None


async def resolve_and_merge_company(discovery: dict[str, Any]) -> str:
    """Trả company_id — tạo mới hoặc merge override vào company đã có (theo tên+địa chỉ)."""
    name = discovery.get("company_name") or "(unknown)"
    address = discovery.get("address")
    key = company_identity_key(name, address)
    pains = discovery.get("pain_points_raw") or []
    emp = discovery.get("employee_count")
    try:
        emp = int(emp) if emp is not None else None
    except (TypeError, ValueError):
        emp = None

    async with engine.begin() as conn:
        row = (
            await conn.execute(
                _UPSERT_COMPANY,
                {
                    "name": name,
                    "key": key,
                    "corp": _s(discovery.get("corporate_number")),
                    "address": _s(address),
                    "industry": _s(discovery.get("industry")),
                    "pains": json.dumps(pains, ensure_ascii=False),
                    "budget": _s(discovery.get("budget")),
                    "timing": _s(discovery.get("timing")),
                    "employee": emp,
                    "email": _s(discovery.get("contact_email")),
                },
            )
        ).first()
    return str(row[0])


def _build_activities(values: dict[str, Any]) -> list[dict[str, Any]]:
    """Dựng activity entries của 1 workflow để append vào company timeline.

    Key phân biệt = f'{workflow_id}:{kind}' → sync lại nhiều lần chỉ cập nhật tại
    chỗ (không nhân đôi); mỗi workflow đóng góp entry riêng."""
    wid = values.get("workflow_id")
    out: list[dict[str, Any]] = []

    outreach = values.get("outreach") or {}
    subject = outreach.get("subject_line")
    if subject:
        sent_at = outreach.get("sent_at")
        out.append(
            {
                "workflow_id": wid,
                "kind": "mail",
                "title": "mail_sent" if sent_at else "mail_draft",
                "detail": subject,
                "at": sent_at or outreach.get("drafted_at") or values.get("profile", {}).get("profiled_at"),
            }
        )

    proposal = values.get("proposal") or {}
    # P1: pitch_architect là stub (slide_count=0) → bỏ qua; chỉ append proposal thật.
    if proposal.get("slide_deck_path") or (proposal.get("slide_count") or 0) > 0:
        out.append(
            {
                "workflow_id": wid,
                "kind": "proposal",
                "title": "proposal_ready",
                "detail": proposal.get("architect_rationale") or "",
                "at": proposal.get("architected_at"),
            }
        )
    return out


def _merge_activities(existing: list[dict[str, Any]], fresh: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Upsert theo key (workflow_id:kind): thay tại chỗ nếu đã có, thêm nếu mới."""
    by_key: dict[str, dict[str, Any]] = {f"{a.get('workflow_id')}:{a.get('kind')}": a for a in existing}
    for a in fresh:
        by_key[f"{a.get('workflow_id')}:{a.get('kind')}"] = a
    return list(by_key.values())


_SYNC_COMPANY = text(
    """
    UPDATE companies SET
        pain_points      = CASE WHEN jsonb_array_length(CAST(:pains AS jsonb)) > 0
                                THEN CAST(:pains AS jsonb) ELSE pain_points END,
        budget           = COALESCE(:budget, budget),
        timing           = COALESCE(:timing, timing),
        industry         = COALESCE(:industry, industry),
        employee_count   = COALESCE(:employee, employee_count),
        contact_email    = COALESCE(:email, contact_email),
        fit_score        = COALESCE(:fit, fit_score),
        lead_temperature = COALESCE(CAST(:temp AS lead_temperature), lead_temperature),
        activities       = CAST(:activities AS jsonb),
        workflow_count   = (SELECT count(*) FROM workflows WHERE company_id = CAST(:cid AS uuid))
    WHERE company_id = CAST(:cid AS uuid)
    """
)


# Trường được phép sửa tay ở màn chi tiết (PATCH /companies/{id}).
# Chia theo cách bind vào SQL để build UPDATE động an toàn (chỉ set field client gửi).
_EDITABLE_TEXT = (
    "company_name", "corporate_number", "address", "industry", "budget", "timing",
    "contact_email", "website", "linkedin_url", "dx_maturity", "recommended_service",
    "last_news", "followup_status", "next_action",
)
_EDITABLE_INT = ("employee_count", "founded_year", "fit_score", "ai_readiness_score", "meeting_probability")


async def update_company(company_id: str, fields: dict[str, Any]) -> bool:
    """Cập nhật thông tin công ty (sửa tay). Chỉ set các field có trong `fields`.

    Trả True nếu company tồn tại (kể cả khi không có field hợp lệ), False nếu không tìm thấy.
    Text rỗng → NULL. pain_points nhận list[str]; lead_temperature nhận enum hoặc None.
    """
    sets: list[str] = []
    params: dict[str, Any] = {"cid": company_id}

    for col in _EDITABLE_TEXT:
        if col in fields:
            sets.append(f"{col} = :{col}")
            params[col] = _s(fields[col])
    for col in _EDITABLE_INT:
        if col in fields:
            v = fields[col]
            try:
                params[col] = int(v) if v is not None and v != "" else None
            except (TypeError, ValueError):
                params[col] = None
            sets.append(f"{col} = :{col}")
    if "pain_points" in fields:
        pains = [str(p).strip() for p in (fields["pain_points"] or []) if str(p).strip()]
        sets.append("pain_points = CAST(:pains AS jsonb)")
        params["pains"] = json.dumps(pains, ensure_ascii=False)
    if "lead_temperature" in fields:
        sets.append("lead_temperature = CAST(:temp AS lead_temperature)")
        params["temp"] = _s(fields["lead_temperature"])

    async with engine.begin() as conn:
        if not sets:
            exists = (
                await conn.execute(
                    text("SELECT 1 FROM companies WHERE company_id = CAST(:cid AS uuid)"), {"cid": company_id}
                )
            ).first()
            return exists is not None
        row = (
            await conn.execute(
                text(
                    f"UPDATE companies SET {', '.join(sets)} "
                    "WHERE company_id = CAST(:cid AS uuid) RETURNING company_id"
                ),
                params,
            )
        ).first()
    return row is not None


async def sync_company_from_workflow(company_id: str | None, values: dict[str, Any]) -> None:
    """Đồng bộ state workflow → company (override + append) sau mỗi lần chạy graph."""
    if not company_id:
        return
    discovery = values.get("discovery") or {}
    profile = values.get("profile") or {}
    pains = discovery.get("pain_points_raw") or []
    emp = profile.get("employee_count")
    if emp is None:
        emp = discovery.get("employee_count")
    try:
        emp = int(emp) if emp is not None else None
    except (TypeError, ValueError):
        emp = None
    fit = profile.get("fit_score")

    async with engine.begin() as conn:
        existing = (
            await conn.execute(
                text("SELECT activities FROM companies WHERE company_id = CAST(:cid AS uuid)"),
                {"cid": company_id},
            )
        ).scalar_one_or_none()
        if existing is None:
            return  # company đã bị xóa → bỏ qua
        merged = _merge_activities(list(existing or []), _build_activities(values))
        await conn.execute(
            _SYNC_COMPANY,
            {
                "cid": company_id,
                "pains": json.dumps(pains, ensure_ascii=False),
                "budget": _s(discovery.get("budget")),
                "timing": _s(discovery.get("timing")),
                "industry": _s(profile.get("industry") or discovery.get("industry")),
                "employee": emp,
                # Email liên hệ workflow đang dùng (nếu có) → điền vào company; company đã
                # có email thì COALESCE giữ nguyên (không xóa bằng NULL).
                "email": _s(discovery.get("contact_email")),
                "fit": int(fit) if fit is not None else None,
                "temp": discovery.get("lead_temperature"),
                "activities": json.dumps(merged, ensure_ascii=False),
            },
        )
