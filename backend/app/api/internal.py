"""Internal jobs — cron triggers ([06 § Internal jobs], [07-deployment]).

Prefix `/internal`, bảo vệ bằng header `X-Internal-Job-Key` (nếu cấu hình).
"""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException

from app.core.config import settings
from app.services.senses_service import senses_service

router = APIRouter(prefix="/internal", tags=["internal"])


def _check_key(x_internal_job_key: str | None) -> None:
    if settings.internal_job_key and x_internal_job_key != settings.internal_job_key:
        raise HTTPException(401, detail={"error": {"code": "UNAUTHORIZED", "message": "bad internal job key"}})


@router.post("/jobs/senses-scan")
async def senses_scan_job(x_internal_job_key: str | None = Header(default=None)):
    _check_key(x_internal_job_key)
    prefs = [p.strip() for p in settings.houjin_pref_priority.split(",") if p.strip()]
    job_id = await senses_service.start_houjin_scan(
        kind="株式会社", pref_names=prefs, city_name=None, max_pages=1
    )
    return {"job_id": job_id, "status": "accepted"}


@router.post("/jobs/inbound-poll")
async def inbound_poll_job(x_internal_job_key: str | None = Header(default=None)):
    """IMAP poll Titan — bắt reply/bounce → resume/suppress ([04 § poll_inbox])."""
    _check_key(x_internal_job_key)
    from app.tools.internal.imap_poller import poll_inbox

    return await poll_inbox()


@router.post("/jobs/followup-dispatch")
async def followup_dispatch_job(x_internal_job_key: str | None = Header(default=None)):
    """Resume workflow tới hạn next_followup_at → touch kế (≤ SEND_BATCH_LIMIT) ([09 §A])."""
    _check_key(x_internal_job_key)
    from app.services.workflow_service import service

    return await service.dispatch_followups(settings.send_batch_limit)
