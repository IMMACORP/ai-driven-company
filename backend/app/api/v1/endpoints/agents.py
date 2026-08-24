"""Agents & Jobs API — senses scan (houjin) + import Excel ([06 § Agents])."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.core.config import settings
from app.services.senses_service import senses_service

router = APIRouter(prefix="/agents", tags=["agents"])

# Thư mục lưu file Excel người dùng upload (Console). Nằm trong temp OS — job import
# chạy nền đọc file bằng file_path nên phải tồn tại tới khi job load xong.
_UPLOAD_DIR = Path(tempfile.gettempdir()) / "ai_revenue_uploads"
_ALLOWED_EXCEL_EXT = {".xlsx", ".xlsm", ".xls"}


class HoujinScanParams(BaseModel):
    kind: str = "株式会社"
    pref_names: list[str] | None = None
    city_name: str | None = None
    max_pages: int = 2


class SensesScanRequest(BaseModel):
    platforms: list[str] = ["houjin"]
    houjin: HoujinScanParams = HoujinScanParams()
    criteria_key: str | None = None  # bộ tiêu chí ICP ([12-criteria-scan]); None → mặc định
    # Số công ty muốn scan lần này (Console nhập). None → trần mặc định `scan_max_companies`.
    # Trần cứng để 1 lần bấm không kéo hàng nghìn lượt crawl/điều tra.
    limit: int | None = Field(default=None, ge=1, le=200)


class ImportExcelRequest(BaseModel):
    file_path: str | None = None
    s3_uri: str | None = None
    sheet: str | None = None
    mapping: dict | None = None
    criteria_key: str | None = None


@router.post("/senses/scan", status_code=202)
async def senses_scan(body: SensesScanRequest):
    # Nguồn discovery do bộ tiêu chí quyết (discovery_source): gbizinfo | houjin | web.
    # pref_names để None → SensesService suy ra từ location của profile (fallback env).
    prefs = body.houjin.pref_names or None
    try:
        job_id = await senses_service.start_scan(
            kind=body.houjin.kind,
            pref_names=prefs,
            city_name=body.houjin.city_name,
            max_pages=body.houjin.max_pages,
            criteria_key=body.criteria_key,
            limit=body.limit,
        )
    except RuntimeError as exc:  # cost circuit breaker
        raise HTTPException(503, detail={"error": {"code": "BUDGET_BREAKER", "message": str(exc)}}) from exc
    return {"job_id": job_id, "status": "accepted", "message": "Senses houjin scan started"}


@router.get("/leads/import-excel/template")
async def download_excel_template():
    """Tải file mẫu ImputTemplate.xlsx để người dùng điền input rồi upload lại."""
    path = settings.resolved_excel_template_path
    if not os.path.exists(path):
        raise HTTPException(404, detail={"error": {"code": "TEMPLATE_NOT_FOUND", "message": path}})
    return FileResponse(
        path,
        filename="ImputTemplate.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@router.post("/leads/import-excel/upload")
async def upload_excel(file: UploadFile = File(...)):
    """Nhận file Excel người dùng upload → lưu vào temp → trả file_path server-side.

    file_path này dùng làm input cho POST /leads/import-excel (thay file mặc định).
    """
    ext = Path(file.filename or "").suffix.lower()
    if ext not in _ALLOWED_EXCEL_EXT:
        raise HTTPException(
            422,
            detail={"error": {"code": "INVALID_FILE_TYPE", "message": f"Chỉ chấp nhận Excel {sorted(_ALLOWED_EXCEL_EXT)}"}},
        )
    _UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    dest = _UPLOAD_DIR / f"{uuid4().hex}{ext}"
    data = await file.read()
    dest.write_bytes(data)
    return {"file_path": str(dest), "filename": file.filename, "size": len(data)}


@router.post("/leads/import-excel", status_code=202)
async def import_excel(body: ImportExcelRequest):
    path = body.file_path or settings.excel_leads_path
    if not path and not body.s3_uri:
        path = settings.resolved_excel_leads_path
    job_id = await senses_service.start_excel_import(
        file_path=path, s3_uri=body.s3_uri, sheet=body.sheet, mapping=body.mapping, criteria_key=body.criteria_key
    )
    return {"job_id": job_id, "status": "accepted", "message": "Excel import started"}


@router.get("/senses/scan/{job_id}")
async def get_scan_job(job_id: str):
    job = await senses_service.get_job(job_id)
    if not job:
        raise HTTPException(404, detail={"error": {"code": "WORKFLOW_NOT_FOUND", "message": job_id}})
    return job


@router.post("/senses/scan/{job_id}/stop")
async def stop_scan_job(job_id: str):
    """Dừng scan đang chạy (cooperative) — ngừng sweep/spawn thêm, giữ phần đã tạo."""
    job = await senses_service.request_stop(job_id)
    if not job:
        raise HTTPException(404, detail={"error": {"code": "WORKFLOW_NOT_FOUND", "message": job_id}})
    return job
