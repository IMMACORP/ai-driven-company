"""Compliance API — suppression management ([09], [06])."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.tools.internal.suppression import add_suppression, remove_suppression

router = APIRouter(prefix="/compliance", tags=["compliance"])


class SuppressRequest(BaseModel):
    corporate_number: str | None = None
    company_name: str | None = None
    reason: str = "manual_block"
    source: str = "api"


@router.post("/suppress", status_code=201)
async def suppress(body: SuppressRequest):
    await add_suppression(
        corporate_number=body.corporate_number,
        company_name=body.company_name,
        reason=body.reason,
        source=body.source,
    )
    return {"status": "suppressed", "reason": body.reason}


@router.delete("/suppress/{corporate_number}")
async def unsuppress(corporate_number: str):
    n = await remove_suppression(corporate_number)
    return {"status": "removed", "deleted": n}
