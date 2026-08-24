"""Contact discovery — homepage → email/contact_channel ([11 §3]).

Lead có sẵn website/email (Excel) → dùng luôn. Thiếu → find_company_homepage
(gBizINFO trước → CSE) + crawl_corporate_site trích email.
"""

from __future__ import annotations

from typing import Any

from app.tools.mcp_client import call_mcp_tool


async def discover_contact(lead: dict[str, Any]) -> dict[str, Any]:
    """Trả {homepage_url, contact_email, contact_channel, signals}."""
    homepage = lead.get("website")
    email = lead.get("email")
    signals: dict = {}

    if not homepage:
        res = await call_mcp_tool(
            "japan-corp-api",
            "find_company_homepage",
            {
                "company_name": lead.get("company_name", ""),
                "address": lead.get("address") or "",
                "corporate_number": lead.get("corporate_number") or "",
            },
        )
        homepage = res.get("homepage_url")

    if homepage and not email:
        crawl = await call_mcp_tool("scraper", "crawl_corporate_site", {"base_url": homepage})
        emails = crawl.get("emails", []) if isinstance(crawl, dict) else []
        signals = crawl.get("signals", {}) if isinstance(crawl, dict) else {}
        email = emails[0] if emails else None

    if email:
        channel = "email"
    elif homepage:
        channel = "form"  # có site nhưng không email công khai → P1 xếp riêng
    else:
        channel = "none"

    return {"homepage_url": homepage, "contact_email": email, "contact_channel": channel, "signals": signals}
