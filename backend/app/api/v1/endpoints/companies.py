"""Companies API — company là thực thể độc lập, gộp nhiều workflows.

`GET /companies` list company (đã gộp, không còn record trùng như list workflow cũ).
`GET /companies/{id}` chi tiết company (override attrs + activities) + list workflows.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from sqlalchemy import text

from app.core.database import engine
from app.services.company_service import update_company
from app.services.investigation_service import get_search_quota, investigation_service

router = APIRouter(prefix="/companies", tags=["companies"])


class InvestigateRequest(BaseModel):
    company_ids: list[str] = []


class CompanyUpdate(BaseModel):
    """Body PATCH /companies/{id} — mọi field optional; chỉ field client gửi mới được set."""

    company_name: str | None = None
    corporate_number: str | None = None
    address: str | None = None
    industry: str | None = None
    contact_email: str | None = None
    budget: str | None = None
    timing: str | None = None
    employee_count: int | None = None
    founded_year: int | None = None
    fit_score: int | None = Field(default=None, ge=0, le=100)
    lead_temperature: str | None = None
    pain_points: list[str] | None = None
    # ── Trường mở rộng (026/027 — sửa tay ở màn chi tiết) ──
    website: str | None = None
    linkedin_url: str | None = None
    ai_readiness_score: int | None = Field(default=None, ge=0, le=100)
    dx_maturity: str | None = None
    recommended_service: str | None = None
    last_news: str | None = None
    followup_status: str | None = None
    next_action: str | None = None
    meeting_probability: int | None = Field(default=None, ge=0, le=100)


@router.get("")
async def list_companies(
    lead_temperature: str | None = None,
    has_email: bool | None = None,
    page: int = Query(1, ge=1),
    limit: int = Query(200, ge=1, le=500),
):
    where: list[str] = []
    params: dict = {}
    if lead_temperature:
        where.append("lead_temperature = CAST(:temp AS lead_temperature)")
        params["temp"] = lead_temperature
    if has_email is not None:
        # Cờ "có email" — lọc nhanh công ty đã có địa chỉ liên hệ để gửi outbound.
        where.append("contact_email IS NOT NULL" if has_email else "contact_email IS NULL")
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    offset = (page - 1) * limit
    async with engine.connect() as conn:
        total = (await conn.execute(text(f"SELECT count(*) FROM companies {clause}"), params)).scalar_one()
        rows = (
            await conn.execute(
                text(
                    f"""
                    SELECT company_id, company_name, industry, fit_score, lead_temperature,
                           workflow_count, corporate_number, contact_email, updated_at,
                           investigation_status, investigated_at, unsubscribed_at
                    FROM companies {clause}
                    ORDER BY updated_at DESC
                    LIMIT :limit OFFSET :offset
                    """
                ),
                {**params, "limit": limit, "offset": offset},
            )
        ).mappings().all()
    data = [
        {
            "company_id": str(r["company_id"]),
            "company_name": r["company_name"],
            "industry": r["industry"],
            "fit_score": r["fit_score"],
            "lead_temperature": r["lead_temperature"],
            "workflow_count": r["workflow_count"],
            "corporate_number": r["corporate_number"],
            "contact_email": r["contact_email"],
            "has_email": r["contact_email"] is not None,
            "updated_at": r["updated_at"].isoformat(),
            "investigation_status": r["investigation_status"],
            "investigated_at": r["investigated_at"].isoformat() if r["investigated_at"] else None,
            "unsubscribed_at": r["unsubscribed_at"].isoformat() if r["unsubscribed_at"] else None,
        }
        for r in rows
    ]
    return {"data": data, "meta": {"page": page, "limit": limit, "total": total, "has_next": offset + limit < total}}


@router.post("/investigate")
async def investigate_companies(body: InvestigateRequest):
    """Điều tra (enrich) các company được chọn ở nền → cập nhật record company.

    Trả ngay {queued, company_ids}; FE poll GET /companies để theo dõi
    investigation_status (pending→running→done/failed) từng dòng.
    """
    ids = [i.strip() for i in body.company_ids if i and i.strip()]
    if not ids:
        raise HTTPException(400, detail={"error": {"code": "NO_COMPANY_SELECTED", "message": "company_ids rỗng"}})
    return await investigation_service.start_investigation(ids)


@router.post("/create-workflows")
async def create_workflows_from_companies(body: InvestigateRequest):
    """Tạo workflow outbound cho các company được chọn (dùng data đã điều tra).

    Chạy nền → trả ngay {queued}; workflow xuất hiện dần ở /workflows và
    company.workflow_count tăng.
    """
    from app.services.workflow_service import service

    ids = [i.strip() for i in body.company_ids if i and i.strip()]
    if not ids:
        raise HTTPException(400, detail={"error": {"code": "NO_COMPANY_SELECTED", "message": "company_ids rỗng"}})
    return await service.create_from_companies(ids)


@router.get("/search-quota")
async def search_quota(force: bool = False):
    """Quota search còn lại (Tavily free) để hiển thị ở màn companies.

    Có cache TTL (Tavily /usage bị rate-limit) — `force=true` (nút refresh) bỏ qua cache.
    Đăng ký TRƯỚC /{company_id} để không bị nuốt bởi path param.
    """
    return await get_search_quota(force=force)


@router.patch("/{company_id}")
async def patch_company(company_id: str, body: CompanyUpdate):
    """Sửa tay thông tin công ty (trường cũ + mở rộng). Chỉ cập nhật field client gửi.

    Trả về chi tiết company sau cập nhật (giống GET /companies/{id}).
    """
    fields = body.model_dump(exclude_unset=True)
    found = await update_company(company_id, fields)
    if not found:
        raise HTTPException(404, detail={"error": {"code": "COMPANY_NOT_FOUND", "message": company_id}})
    return await get_company(company_id)


@router.get("/{company_id}")
async def get_company(company_id: str):
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    """
                    SELECT company_id, company_name, identity_key, corporate_number, address,
                           industry, pain_points, budget, timing, employee_count, founded_year,
                           contact_email, fit_score, lead_temperature, activities, workflow_count,
                           enrichment, investigation_status, investigated_at, investigation_error,
                           unsubscribed_at, created_at, updated_at,
                           website, linkedin_url, ai_readiness_score, dx_maturity,
                           recommended_service, last_news, followup_status, next_action,
                           meeting_probability
                    FROM companies WHERE company_id = CAST(:cid AS uuid)
                    """
                ),
                {"cid": company_id},
            )
        ).mappings().first()
        if not row:
            raise HTTPException(404, detail={"error": {"code": "COMPANY_NOT_FOUND", "message": company_id}})
        workflows = (
            await conn.execute(
                text(
                    """
                    SELECT workflow_id, company_name, pipeline_status, current_node,
                           lead_temperature, fit_score, pending_approval_type,
                           source_platform, recommended_case_study_id,
                           state_snapshot->>'name_dedupe_date' AS name_dedupe_date,
                           created_at, updated_at
                    FROM workflows
                    WHERE company_id = CAST(:cid AS uuid) AND archived_at IS NULL
                    ORDER BY updated_at DESC
                    """
                ),
                {"cid": company_id},
            )
        ).mappings().all()

    return {
        "company_id": str(row["company_id"]),
        "company_name": row["company_name"],
        "corporate_number": row["corporate_number"],
        "address": row["address"],
        "industry": row["industry"],
        "pain_points": row["pain_points"] or [],
        "budget": row["budget"],
        "timing": row["timing"],
        "employee_count": row["employee_count"],
        "founded_year": row["founded_year"],
        # Email công ty (cột hạng nhất); enrichment.contact_email giữ nguyên làm dấu vết điều tra.
        "contact_email": row["contact_email"] or (row["enrichment"] or {}).get("contact_email"),
        "has_email": bool(row["contact_email"] or (row["enrichment"] or {}).get("contact_email")),
        "fit_score": row["fit_score"],
        "lead_temperature": row["lead_temperature"],
        "website": row["website"],
        "linkedin_url": row["linkedin_url"],
        "ai_readiness_score": row["ai_readiness_score"],
        "dx_maturity": row["dx_maturity"],
        "recommended_service": row["recommended_service"],
        "last_news": row["last_news"],
        "followup_status": row["followup_status"],
        "next_action": row["next_action"],
        "meeting_probability": row["meeting_probability"],
        "activities": row["activities"] or [],
        "workflow_count": row["workflow_count"],
        "enrichment": row["enrichment"] or {},
        "investigation_status": row["investigation_status"],
        "investigated_at": row["investigated_at"].isoformat() if row["investigated_at"] else None,
        "investigation_error": row["investigation_error"],
        "unsubscribed_at": row["unsubscribed_at"].isoformat() if row["unsubscribed_at"] else None,
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
        "workflows": [
            {
                "workflow_id": str(w["workflow_id"]),
                "company_name": w["company_name"],
                "pipeline_status": w["pipeline_status"],
                "current_node": w["current_node"],
                "lead_temperature": w["lead_temperature"],
                "fit_score": w["fit_score"],
                "pending_approval_type": w["pending_approval_type"],
                "source_platform": w["source_platform"],
                "recommended_case_study_id": w["recommended_case_study_id"],
                "name_dedupe_date": w["name_dedupe_date"],
                "created_at": w["created_at"].isoformat(),
                "updated_at": w["updated_at"].isoformat(),
            }
            for w in workflows
        ],
    }
