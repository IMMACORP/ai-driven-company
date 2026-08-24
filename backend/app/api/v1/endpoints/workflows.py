"""Workflows API — tạo/chạy pipeline, list, state, graph-history.

[06-agent-api-contract.md § Workflows API].
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text

from app.core.database import engine
from app.schemas.workflow import CreateWorkflowRequest, CreateWorkflowResponse
from app.services.workflow_service import get_processing, service

router = APIRouter(prefix="/workflows", tags=["workflows"])


class InterestRequest(BaseModel):
    customer_response: str = "interested"
    notes: str | None = None


@router.post("", response_model=CreateWorkflowResponse, status_code=201)
async def create_workflow(body: CreateWorkflowRequest):
    # Bất đồng bộ: tạo row workflow + trả ngay; graph (senses→profiler→copywriter→critic)
    # chạy nền, FE thấy workflow xuất hiện & tiến triển qua SSE. Không phải chờ quay.
    result = await service.create_from_seed(
        mode=body.mode,
        discovery=body.discovery.model_dump(),
        profile_seed=body.profile_seed.model_dump() if body.profile_seed else None,
        background=True,
    )
    return CreateWorkflowResponse(
        workflow_id=result["workflow_id"],
        thread_id=result["workflow_id"],
        pipeline_status=result["status"],
        current_node=result["node"],
        pending_approval_type=result["pending"],
        is_interrupted=result["is_interrupted"],
    )


@router.get("")
async def list_workflows(
    status: str | None = None,
    pending_approval: bool | None = None,
    lead_temperature: str | None = None,
    company_id: str | None = None,
    open_: bool = Query(False, alias="open"),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=500),
):
    where = ["archived_at IS NULL"]
    params: dict = {}
    if company_id:
        where.append("company_id = CAST(:company_id AS uuid)")
        params["company_id"] = company_id
    if status:
        statuses = [s.strip() for s in status.split(",")]
        where.append("pipeline_status = ANY(CAST(:statuses AS pipeline_status[]))")
        params["statuses"] = statuses
    if open_:
        where.append("pipeline_status <> CAST('closed' AS pipeline_status)")
    if pending_approval:
        where.append("pending_approval_type IS NOT NULL")
    if lead_temperature:
        where.append("lead_temperature = CAST(:temp AS lead_temperature)")
        params["temp"] = lead_temperature

    clause = " AND ".join(where)
    offset = (page - 1) * limit
    async with engine.connect() as conn:
        total = (await conn.execute(text(f"SELECT count(*) FROM workflows WHERE {clause}"), params)).scalar_one()
        rows = (
            await conn.execute(
                text(
                    f"""
                    SELECT workflow_id, company_name, pipeline_status, current_node,
                           lead_temperature, fit_score, pending_approval_type,
                           source_platform, recommended_case_study_id,
                           state_snapshot->'profile'->>'industry' AS industry,
                           state_snapshot->>'name_dedupe_date' AS name_dedupe_date,
                           created_at, updated_at
                    FROM workflows WHERE {clause}
                    -- Open (chưa 'closed') lên trước, 'closed' xuống cuối; trong mỗi
                    -- nhóm mới cập nhật lên đầu.
                    ORDER BY (pipeline_status = CAST('closed' AS pipeline_status)) ASC,
                             updated_at DESC
                    LIMIT :limit OFFSET :offset
                    """
                ),
                {**params, "limit": limit, "offset": offset},
            )
        ).mappings().all()

    data = [
        {
            "workflow_id": str(r["workflow_id"]),
            "company_name": r["company_name"],
            "pipeline_status": r["pipeline_status"],
            "current_node": r["current_node"],
            "lead_temperature": r["lead_temperature"],
            "fit_score": r["fit_score"],
            "pending_approval_type": r["pending_approval_type"],
            "source_platform": r["source_platform"],
            "recommended_case_study_id": r["recommended_case_study_id"],
            "industry": r["industry"],
            "name_dedupe_date": r["name_dedupe_date"],
            "created_at": r["created_at"].isoformat(),
            "updated_at": r["updated_at"].isoformat(),
        }
        for r in rows
    ]
    return {"data": data, "meta": {"page": page, "limit": limit, "total": total, "has_next": offset + limit < total}}


@router.get("/{workflow_id}")
async def get_workflow(workflow_id: str):
    state = await service.get_state(workflow_id)
    if not state:
        raise HTTPException(status_code=404, detail={"error": {"code": "WORKFLOW_NOT_FOUND", "message": workflow_id}})
    # `processing` nằm ở bảng workflows (không thuộc graph state) — màn Mail Review dùng nó
    # để biết backend đang viết lại / đang gửi và khóa nút duyệt.
    return {**state, "processing": await get_processing(workflow_id)}


@router.patch("/{workflow_id}/interest")
async def mark_interest(workflow_id: str, body: InterestRequest):
    """Human/reply đánh dấu quan tâm → resume `wait_response` ([06 § interest])."""
    state = await service.get_state(workflow_id)
    if not state:
        raise HTTPException(status_code=404, detail={"error": {"code": "WORKFLOW_NOT_FOUND", "message": workflow_id}})
    result = await service.handle_inbound_reply(workflow_id, body.notes or "")
    return result


@router.post("/{workflow_id}/reopen-mail")
async def reopen_mail(workflow_id: str):
    """Mở lại workflow đã gửi về cổng duyệt mail để sửa + gửi lại ([resend])."""
    state = await service.get_state(workflow_id)
    if not state:
        raise HTTPException(status_code=404, detail={"error": {"code": "WORKFLOW_NOT_FOUND", "message": workflow_id}})
    return await service.reopen_mail(workflow_id, background=True)


@router.post("/{workflow_id}/close")
async def close_workflow(workflow_id: str):
    """Đóng thủ công 1 workflow → pipeline_status='closed' (bộ lọc Open sẽ ẩn)."""
    state = await service.get_state(workflow_id)
    if not state:
        raise HTTPException(status_code=404, detail={"error": {"code": "WORKFLOW_NOT_FOUND", "message": workflow_id}})
    return await service.close_workflow(workflow_id)


@router.get("/{workflow_id}/conversation")
async def get_conversation(workflow_id: str):
    """Thread hội thoại SDR + intent + booking ([09], [06])."""
    state = await service.get_state(workflow_id)
    if not state:
        raise HTTPException(status_code=404, detail={"error": {"code": "WORKFLOW_NOT_FOUND", "message": workflow_id}})
    return {
        "workflow_id": workflow_id,
        "conversation": state.get("conversation", {}),
        "engagement": state.get("engagement", {}),
    }


@router.get("/{workflow_id}/graph-history")
async def get_graph_history(workflow_id: str):
    history = await service.graph_history(workflow_id)
    if not history:
        raise HTTPException(status_code=404, detail={"error": {"code": "WORKFLOW_NOT_FOUND", "message": workflow_id}})
    return history
