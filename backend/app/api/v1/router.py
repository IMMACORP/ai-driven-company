"""Aggregate router cho /api/v1."""

from __future__ import annotations

from fastapi import APIRouter

from app.core.config import settings
from app.api.v1.endpoints import (
    agents,
    approvals,
    assistant,
    companies,
    compliance,
    dashboard,
    knowledge,
    observability,
    tools,
    workflows,
)

# Router nghiệp vụ — bọc guard require_user khi mount ở main.py (cần đăng nhập).
api_router = APIRouter()
api_router.include_router(workflows.router)
api_router.include_router(companies.router)
api_router.include_router(approvals.router)
api_router.include_router(assistant.router)
api_router.include_router(agents.router)
api_router.include_router(tools.router)
api_router.include_router(compliance.router)
api_router.include_router(dashboard.router)
api_router.include_router(observability.router)
api_router.include_router(knowledge.router)

# Router PUBLIC (không guard) — sanity/codegen + config public cho FE.
public_router = APIRouter()


@public_router.get("/ping", tags=["ops"])
async def ping() -> dict[str, str]:
    """Sanity check cho FE codegen / kết nối api-client."""
    return {"pong": "ok"}


@public_router.get("/config/public", tags=["ops"])
async def public_config() -> dict[str, str | bool | None]:
    """Cấu hình public cho FE — đọc từ .env.local (repo root), không cần NEXT_PUBLIC_ bundle."""
    from app.tools.internal.smtp_sender import resolved_legal_footer_body

    return {
        "demo_contact_email": settings.demo_contact_email,
        "demo_force_contact_email": bool(settings.demo_force_contact_email and settings.demo_contact_email),
        "sender_name": settings.resolved_sender_name,
        "smtp_configured": bool(settings.titan_email and settings.titan_password),
        "legal_footer": resolved_legal_footer_body(),
    }
