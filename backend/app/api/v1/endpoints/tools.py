"""Tools health — MCP Integrations Dashboard ([04 § Health check], [06])."""

from __future__ import annotations

from fastapi import APIRouter

from app.core.database import ping_db
from app.tools.mcp_client import list_server_tools

router = APIRouter(prefix="/tools", tags=["tools"])


@router.get("/health")
async def tools_health():
    japan = await list_server_tools("japan-corp-api")
    scraper = await list_server_tools("scraper")
    rag_ok = await ping_db()
    return {
        "japan-corp-api": japan,
        "scraper": scraper,
        "internal": {"rag": "ok" if rag_ok else "degraded", "mail": "not_configured"},
    }
