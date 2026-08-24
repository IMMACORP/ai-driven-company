# /// script
# requires-python = ">=3.12"
# dependencies = ["mcp>=1.2", "httpx>=0.27", "beautifulsoup4>=4.12", "lxml>=5.0"]
# ///
"""MCP Server `scraper` — crawl website (M2.1).

[04-agent-tools-mcp.md § MCP Server 2]. Transport: stdio (FastMCP).
P1: dùng httpx + BeautifulSoup (nhẹ, tất định). Production có thể thay bằng
Crawl4AI (JS render) — cùng tool contract.

Tools: `crawl_url`, `crawl_corporate_site`.
ENV: SCRAPER_USER_AGENT, SCRAPER_RATE_LIMIT_RPM.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from mcp.server.fastmcp import FastMCP

USER_AGENT = os.getenv("SCRAPER_USER_AGENT", "SampleCo-RevenueBot/1.0 (+https://sample.example.com)")
TIMEOUT = httpx.Timeout(20.0)

mcp = FastMCP("scraper")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _html_to_text(html: str, max_chars: int) -> tuple[str, str]:
    soup = BeautifulSoup(html, "lxml")
    title = (soup.title.string or "").strip() if soup.title else ""
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = re.sub(r"\n{3,}", "\n\n", soup.get_text("\n", strip=True))
    return title, text[:max_chars]


_ASSET_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".css", ".js")
# email hợp lệ: domain có TLD chữ cái 2–24 (loại version "1.8.1", asset...)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}")
# false positive hay gặp trong JS/asset (lib@version, sourcemap…)
_FP_LOCAL = ("carousel", "slick", "swiper", "babel", "core-js", "polyfill", "sentry", "example", "domain", "email")


def _extract_emails(html: str) -> list[str]:
    mailtos = {m.split("?")[0] for m in re.findall(r"mailto:([^\"'>\s?]+)", html, re.I)}
    bare = set(_EMAIL_RE.findall(html))
    out: list[str] = []
    seen: set[str] = set()
    for raw in mailtos | bare:
        m = raw.strip().strip(".").lower()
        if m in seen or "@" not in m:
            continue
        local, _, domain = m.partition("@")
        tld = domain.rsplit(".", 1)[-1]
        if not tld.isalpha() or len(tld) < 2:
            continue
        if m.endswith(_ASSET_EXT) or any(fp in local for fp in _FP_LOCAL):
            continue
        seen.add(m)
        out.append(m)
    return out


@mcp.tool()
async def crawl_url(url: str, max_chars: int = 15000, include_links: bool = False) -> dict:
    """Crawl 1 URL → title + text (markdown-ish). Trả error thay vì raise."""
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as c:
            r = await c.get(url)
        title, text = _html_to_text(r.text, max_chars)
        out = {
            "url": url,
            "status_code": r.status_code,
            "title": title,
            "markdown": text,
            "crawled_at": _now(),
            "error": None,
        }
        if include_links:
            out["emails"] = _extract_emails(r.text)
        return out
    except Exception as exc:  # noqa: BLE001
        return {"url": url, "status_code": 0, "title": "", "markdown": "", "crawled_at": _now(), "error": str(exc)}


# Trang chứa email/thông tin công ty — khớp theo href HOẶC anchor text (site JP đặt path
# tùy hứng: /corporate/, /outline.html, /inquiry/… nên đoán path cứng hay trượt).
_LINK_KEYWORDS = (
    "contact", "inquiry", "toiawase", "otoiawase", "company", "corporate", "about", "outline",
    "profile", "overview", "recruit",
    "お問い合わせ", "お問合せ", "問い合わせ", "会社概要", "企業情報", "会社案内", "会社情報",
)


def _discover_links(html: str, base_url: str, limit: int) -> list[str]:
    """Lấy link nội bộ trỏ tới trang liên hệ / giới thiệu công ty (theo href + text)."""
    soup = BeautifulSoup(html, "lxml")
    base_host = urlparse(base_url).netloc.lower().removeprefix("www.")
    out: list[str] = []
    seen: set[str] = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        url = urljoin(base_url, href)
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            continue
        if parsed.netloc.lower().removeprefix("www.") != base_host:
            continue  # chỉ trong cùng site
        if url.lower().endswith(_ASSET_EXT):
            continue
        hay = (href + " " + a.get_text(" ", strip=True)).lower()
        if not any(k in hay for k in _LINK_KEYWORDS):
            continue
        norm = url.split("#")[0]
        if norm in seen:
            continue
        seen.add(norm)
        out.append(norm)
        if len(out) >= limit:
            break
    return out


@mcp.tool()
async def crawl_corporate_site(
    base_url: str,
    paths: list[str] | None = None,
    max_pages: int = 5,
    max_chars_total: int = 40000,
) -> dict:
    """Crawl nhiều trang (top + 会社概要/お問い合わせ tự dò) → aggregated_text + signals + emails.

    Trang chủ được crawl trước, sau đó ĐI THEO LINK trong đó tới các trang liên hệ/giới thiệu.
    Chỉ khi không dò được link nào mới quay về đoán path (/company, /contact…) như trước.
    """
    pages: list[dict] = []
    emails: set[str] = set()
    per_page = max(2000, max_chars_total // max(1, max_pages))
    home = base_url.rstrip("/") or base_url

    async def fetch(c: httpx.AsyncClient, url: str) -> str | None:
        try:
            r = await c.get(url)
            title, text = _html_to_text(r.text, per_page)
            emails.update(_extract_emails(r.text))
            pages.append({"path": url, "title": title, "markdown": text, "status_code": r.status_code})
            return r.text
        except Exception:  # noqa: BLE001
            return None

    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as c:
        if paths:  # caller chỉ định path cụ thể → giữ hành vi cũ
            for p in paths[:max_pages]:
                await fetch(c, home + p)
        else:
            html = await fetch(c, home)
            targets = _discover_links(html, home, max_pages - 1) if html else []
            if not targets:  # site không có link khớp (JS menu…) → đoán path như cũ
                targets = [home + p for p in ("/company", "/about", "/contact", "/お問い合わせ")][: max_pages - 1]
            for url in targets:
                await fetch(c, url)

    aggregated = "\n\n".join(p["markdown"] for p in pages)[:max_chars_total]
    keywords = [k for k in ("FAX", "Excel", "受注", "在庫", "手入力", "オンプレ") if k in aggregated]
    year = next(iter(re.findall(r"(19[5-9]\d|20[0-2]\d)年", aggregated)), None)
    emp = next(iter(re.findall(r"(\d{1,4})\s*名", aggregated)), None)

    return {
        "base_url": base_url,
        "pages": pages,
        "aggregated_text": aggregated,
        "emails": sorted(emails),
        "signals": {
            "found_year": year,
            "found_keywords": keywords,
            "employee_hint": (f"{emp}名" if emp else None),
        },
        "crawled_at": _now(),
    }


if __name__ == "__main__":
    mcp.run()
