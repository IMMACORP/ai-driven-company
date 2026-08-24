"""MCP client — gọi tool trên MCP server qua stdio (spawn per-call).

[04-agent-tools-mcp.md § LangGraph Tool Binding]. P1 default = stdio child:
spawn server, initialize, call_tool, parse JSON. Đơn giản & đúng cho volume P1
(cron, SEND_BATCH_LIMIT=50). Persistent session là tối ưu Phase sau.
"""

from __future__ import annotations

import json
import logging
import os
import shlex
from typing import Any

from app.core.config import settings

logger = logging.getLogger("ai_revenue.mcp")

_COMMANDS = {
    "japan-corp-api": settings.mcp_japan_corp_command,
    "scraper": settings.mcp_scraper_command,
}

# pydantic load .env.local → Settings (KHÔNG vào os.environ). MCP server chạy ở
# subprocess và đọc os.getenv → phải inject các biến này vào env của subprocess.
_MCP_ENV_KEYS = {
    "GBIZINFO_API_TOKEN": "gbizinfo_api_token",
    "SEARCH_API_KEY": "search_api_key",
    "GOOGLE_CSE_ID": "google_cse_id",
    "TAVILY_API_KEY": "tavily_api_key",
    "HOUJIN_INFO_BASE": "houjin_info_base",
    "SCRAPER_USER_AGENT": "scraper_user_agent",
}


def _mcp_env() -> dict[str, str]:
    env = dict(os.environ)
    for env_key, attr in _MCP_ENV_KEYS.items():
        val = getattr(settings, attr, None)
        if val:
            env[env_key] = str(val)
    return env


async def call_mcp_tool(server: str, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Gọi 1 tool MCP, trả dict. Lỗi → {"error": ...} (không raise)."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    cmd = shlex.split(_COMMANDS[server])
    params = StdioServerParameters(command=cmd[0], args=cmd[1:], env=_mcp_env())
    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, arguments)
        # FastMCP: structuredContent (dict) ưu tiên; fallback text content → JSON
        structured = getattr(result, "structuredContent", None)
        if isinstance(structured, dict):
            # FastMCP bọc kết quả dict trong {"result": {...}} đôi khi
            return structured.get("result", structured) if "result" in structured else structured
        parts = [getattr(c, "text", "") for c in (result.content or [])]
        text = "".join(parts).strip()
        return json.loads(text) if text else {}
    except Exception as exc:  # noqa: BLE001
        logger.warning("MCP %s.%s failed: %s", server, tool_name, exc)
        return {"error": str(exc)}


async def list_server_tools(server: str) -> dict[str, Any]:
    """Health check — `tools/list` trên 1 server."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    cmd = shlex.split(_COMMANDS[server])
    params = StdioServerParameters(command=cmd[0], args=cmd[1:], env=_mcp_env())
    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
        names = [t.name for t in tools.tools]
        return {"status": "ok", "tools_registered": len(names), "tools": names}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "tools_registered": 0, "error": str(exc)}
