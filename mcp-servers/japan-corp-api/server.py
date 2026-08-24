# /// script
# requires-python = ">=3.12"
# dependencies = ["mcp>=1.2", "httpx>=0.27", "beautifulsoup4>=4.12", "lxml>=5.0"]
# ///
"""MCP Server `japan-corp-api` — nguồn lead JP + registry enrichment (M2.1/2.2/2.4).

[04-agent-tools-mcp.md § MCP Server 1] + [11-lead-sources.md]. Transport: stdio.
Tools (P1 free):
- `search_houjin_directory` — houjin.info theo kind/pref/city (phân trang)
- `lookup_corporate_registry` — gBizINFO (vốn/ngành/website) — cần GBIZINFO_API_TOKEN
- `find_company_homepage` — gBizINFO website trước → web search fallback → validate
- `web_search` — search web tổng quát (Tavily → Google CSE → DuckDuckGo HTML keyless)

Network/keys cần cho live: houjin.info (web), GBIZINFO_API_TOKEN (free), TAVILY_API_KEY (search
khuyến nghị) hoặc SEARCH_API_KEY+GOOGLE_CSE_ID (CSE). Thiếu key search → tự dùng DuckDuckGo HTML
(không cần key). Thiếu tất cả → degrade gracefully (trả rỗng/none).
"""

from __future__ import annotations

import asyncio
import os
import re
from datetime import datetime, timezone
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from bs4 import BeautifulSoup
from mcp.server.fastmcp import FastMCP

HOUJIN_BASE = os.getenv("HOUJIN_INFO_BASE", "https://www.houjin.info/search/")
USER_AGENT = os.getenv("SCRAPER_USER_AGENT", "SampleCo-RevenueBot/1.0 (+https://sample.example.com)")
GBIZ_TOKEN = os.getenv("GBIZINFO_API_TOKEN", "")
GBIZ_BASE = "https://info.gbiz.go.jp/hojin/v1/hojin"
CSE_KEY = os.getenv("SEARCH_API_KEY", "")
CSE_ID = os.getenv("GOOGLE_CSE_ID", "")
# Tavily — search API cho LLM (thay Google CSE khi CSE bị đóng/không truy cập được).
TAVILY_KEY = os.getenv("TAVILY_API_KEY", "")
TAVILY_URL = "https://api.tavily.com/search"
TIMEOUT = httpx.Timeout(20.0)
# DuckDuckGo HTML endpoint — search web keyless (fallback khi không có CSE key).
# DDG chặn User-Agent kiểu bot (trả 202 rỗng) → phải gửi headers giống trình duyệt.
DDG_HTML = "https://html.duckduckgo.com/html/"
_DDG_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ja,en;q=0.8",
    "Referer": "https://duckduckgo.com/",
}

# Domain loại khỏi homepage discovery (directory / SNS / map)
_BLOCKLIST = (
    "houjin.info", "facebook.com", "twitter.com", "x.com", "instagram.com",
    "linkedin.com", "mapion.co.jp", "itp.ne.jp", "navitime.co.jp",
    "google.com", "wikipedia.org", "youtube.com", "indeed.com",
)

mcp = FastMCP("japan-corp-api")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@mcp.tool()
async def search_houjin_directory(
    kind: str = "株式会社",
    pref_name: str = "",
    city_name: str = "",
    name: str = "",
    address: str = "",
    page: int = 1,
) -> dict:
    """Search houjin.info → list công ty (tên/địa chỉ/法人番号/directory_url).

    Best-effort HTML parse (selector có thể cần tinh chỉnh theo DOM live).
    """
    params = {"kind": kind, "pref_name": pref_name, "city_name": city_name, "name": name, "address": address, "page": page}
    params = {k: v for k, v in params.items() if v}
    companies: list[dict] = []
    error = None
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as c:
            r = await c.get(HOUJIN_BASE, params=params)
        soup = BeautifulSoup(r.text, "lxml")
        # houjin.info: mỗi công ty là link tới /id/{corporate_number}/ hoặc /company/
        for a in soup.select("a[href]"):
            href = a.get("href", "")
            # houjin.info: link chi tiết là /detail/{法人番号 13 số}/
            m = re.search(r"/(?:detail|id|company)/(\d{13})", href)
            text = a.get_text(" ", strip=True)
            if not (m and text and len(text) >= 2):
                continue
            # Anchor gộp: "<名称>法人番号:... 更新:... 所在地:<住所>"
            name = re.split(r"法人番号", text)[0].strip()
            addr_m = re.search(r"所在地[:：]\s*(.+)$", text)
            companies.append(
                {
                    "company_name": name or text,
                    "kind": kind,
                    "prefecture": pref_name or None,
                    "city": city_name or None,
                    "address": (addr_m.group(1).strip() if addr_m else None),
                    "corporate_number": m.group(1),
                    "directory_url": httpx.URL(HOUJIN_BASE).join(href).__str__(),
                }
            )
        # dedupe theo corporate_number
        seen = set()
        uniq = []
        for co in companies:
            if co["corporate_number"] in seen:
                continue
            seen.add(co["corporate_number"])
            uniq.append(co)
        companies = uniq
    except Exception as exc:  # noqa: BLE001
        error = str(exc)

    return {
        "source": "houjin.info",
        "query": params,
        "page": page,
        "companies": companies,
        "count": len(companies),
        "has_more": len(companies) >= 20,  # heuristic; watermark do caller giữ
        "scanned_at": _now(),
        "error": error,
    }


@mcp.tool()
async def lookup_corporate_registry(
    company_name: str = "",
    corporate_number: str = "",
    prefecture: str = "",
) -> dict:
    """gBizINFO — vốn, năm lập, ngành, website. Cần GBIZINFO_API_TOKEN (free)."""
    if not GBIZ_TOKEN:
        return {"found": False, "source": "gbizinfo", "error": "GBIZINFO_API_TOKEN missing", "fetched_at": _now()}
    headers = {"X-hojinInfo-api-token": GBIZ_TOKEN, "Accept": "application/json", "User-Agent": USER_AGENT}
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, headers=headers) as c:
            if corporate_number:
                r = await c.get(f"{GBIZ_BASE}/{corporate_number}")
            else:
                r = await c.get(GBIZ_BASE, params={"name": company_name, "prefecture": prefecture or None})
            r.raise_for_status()
            data = r.json()
        info_list = data.get("hojin-infos") or data.get("hojinInfos") or []
        if not info_list:
            return {"found": False, "source": "gbizinfo", "fetched_at": _now()}
        info = info_list[0]
        return {
            "found": True,
            "corporate_number": info.get("corporate_number"),
            "official_name": info.get("name"),
            "name_kana": info.get("kana"),
            "address": info.get("location"),
            "incorporation_date": info.get("date_of_establishment"),
            "capital_yen": info.get("capital_stock"),
            "employee_count_est": info.get("employee_number"),
            "industry_label": (info.get("business_summary") or info.get("business_items")),
            "website_url": info.get("company_url"),
            "source": "gbizinfo",
            "fetched_at": _now(),
        }
    except Exception as exc:  # noqa: BLE001
        return {"found": False, "source": "gbizinfo", "error": str(exc), "fetched_at": _now()}


@mcp.tool()
async def search_corporate_registry(
    name: str = "",
    prefecture: str = "",
    employee_from: str = "",
    employee_to: str = "",
    page: int = 1,
    limit: int = 20,
) -> dict:
    """gBizINFO /hojin search → list công ty (tên/法人番号/địa chỉ) làm nguồn discovery.

    API yêu cầu `name` (khớp một phần 法人名); `prefecture` phải là MÃ JIS 2 số
    (vd 愛知県=23, 東京都=13) — caller tự map. Kết quả search chỉ có field gọn
    (name/corporate_number/location); employee/設立/website null → bổ sung ở bước web.
    Cần GBIZINFO_API_TOKEN.
    """
    if not GBIZ_TOKEN:
        return {"source": "gbizinfo", "companies": [], "count": 0, "has_more": False,
                "error": "GBIZINFO_API_TOKEN missing", "scanned_at": _now()}
    if not name:
        return {"source": "gbizinfo", "companies": [], "count": 0, "has_more": False,
                "error": "name required (gBizINFO search theo tên)", "scanned_at": _now()}
    headers = {"X-hojinInfo-api-token": GBIZ_TOKEN, "Accept": "application/json", "User-Agent": USER_AGENT}
    params = {
        "name": name,
        "prefecture": prefecture or None,
        "employee_number_from": employee_from or None,
        "employee_number_to": employee_to or None,
        "page": page,
        "limit": limit,
    }
    params = {k: v for k, v in params.items() if v is not None}
    companies: list[dict] = []
    error = None
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, headers=headers) as c:
            r = await c.get(GBIZ_BASE, params=params)
        if r.status_code == 200:
            infos = r.json().get("hojin-infos") or r.json().get("hojinInfos") or []
            for info in infos:
                companies.append({
                    "company_name": info.get("name"),
                    "corporate_number": info.get("corporate_number"),
                    "address": info.get("location"),
                    "postal_code": info.get("postal_code"),
                    "prefecture": prefecture or None,
                })
        else:
            error = f"HTTP {r.status_code}"
    except Exception as exc:  # noqa: BLE001
        error = str(exc)
    return {
        "source": "gbizinfo",
        "query": params,
        "companies": companies,
        "count": len(companies),
        "has_more": len(companies) >= limit,
        "error": error,
        "scanned_at": _now(),
    }


def _valid_homepage(url: str, company_name: str) -> bool:
    try:
        host = urlparse(url).netloc.lower()
    except Exception:  # noqa: BLE001
        return False
    return bool(host) and not any(b in host for b in _BLOCKLIST)


def _decode_ddg_href(href: str) -> str:
    """DDG bọc link kết quả trong redirect `//duckduckgo.com/l/?uddg=<encoded>` → giải mã."""
    if href.startswith("//"):
        href = "https:" + href
    try:
        uddg = parse_qs(urlparse(href).query).get("uddg")
        if uddg:
            return unquote(uddg[0])
    except Exception:  # noqa: BLE001
        pass
    return href


async def _cse_search(query: str, num: int) -> list[dict]:
    """Google Custom Search JSON API → [{title, url, snippet}]. Cần CSE_KEY + CSE_ID.

    KHÔNG dùng raise_for_status (nó nhét URL kèm ?key=... vào exception → rò rỉ key).
    Lỗi → raise message sạch (lý do từ body JSON của Google), không lộ key.
    """
    async with httpx.AsyncClient(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT}) as c:
        r = await c.get(
            "https://www.googleapis.com/customsearch/v1",
            params={"key": CSE_KEY, "cx": CSE_ID, "q": query, "num": min(max(num, 1), 10)},
        )
    if r.status_code != 200:
        reason = ""
        try:
            reason = (r.json().get("error", {}) or {}).get("message", "")
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError(f"CSE HTTP {r.status_code}: {reason or 'request failed'}")
    items = r.json().get("items", [])
    return [
        {"title": it.get("title", ""), "url": it.get("link", ""), "snippet": it.get("snippet", "")}
        for it in items
    ]


def _parse_ddg_html(html: str, num: int) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    out: list[dict] = []
    for res in soup.select("div.result"):
        if "result--ad" in (res.get("class") or []):
            continue
        a = res.select_one("a.result__a")
        if not a:
            continue
        url = _decode_ddg_href(a.get("href", ""))
        title = a.get_text(" ", strip=True)
        sn = res.select_one(".result__snippet")
        snippet = sn.get_text(" ", strip=True) if sn else ""
        if url and title:
            out.append({"title": title, "url": url, "snippet": snippet})
        if len(out) >= num:
            break
    return out


async def _ddg_search(query: str, num: int) -> list[dict]:
    """DuckDuckGo HTML (keyless) → [{title, url, snippet}]. Best-effort.

    DDG rate-limit theo IP: khi gọi dồn có thể trả 202 rỗng. Retry ngắn cho qua
    throttle nhất thời; hết retry vẫn rỗng → trả [] (caller degrade gracefully).
    """
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True, headers=_DDG_HEADERS) as c:
        for attempt in range(3):
            r = await c.post(DDG_HTML, data={"q": query, "kl": "jp-jp"})
            if r.status_code == 200:
                results = _parse_ddg_html(r.text, num)
                if results:
                    return results
            if attempt < 2:  # 202/rỗng → chờ rồi thử lại
                await asyncio.sleep(1.5 * (attempt + 1))
    return []


async def _tavily_search(query: str, num: int) -> list[dict]:
    """Tavily Search API → [{title, url, snippet}]. Cần TAVILY_API_KEY.

    Auth qua Bearer header (không đưa key vào URL/body log). Lỗi → raise message
    sạch lấy từ body JSON, không lộ key.
    """
    payload = {"query": query, "max_results": min(max(num, 1), 20), "search_depth": "basic"}
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {TAVILY_KEY}"}
    async with httpx.AsyncClient(timeout=TIMEOUT) as c:
        r = await c.post(TAVILY_URL, json=payload, headers=headers)
    if r.status_code != 200:
        reason = ""
        try:
            body = r.json()
            reason = body.get("error")
            if not reason:
                d = body.get("detail")
                reason = d.get("error") if isinstance(d, dict) else d
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError(f"Tavily HTTP {r.status_code}: {reason or 'request failed'}")
    items = r.json().get("results", []) or []
    return [
        {"title": it.get("title", ""), "url": it.get("url", ""), "snippet": it.get("content", "")}
        for it in items
    ]


def _search_provider() -> str:
    """Ưu tiên Tavily → Google CSE → DuckDuckGo (keyless) tùy key khả dụng."""
    if TAVILY_KEY:
        return "tavily"
    if CSE_KEY and CSE_ID:
        return "google_cse"
    return "duckduckgo"


async def _run_search(provider: str, query: str, num: int) -> list[dict]:
    if provider == "tavily":
        return await _tavily_search(query, num)
    if provider == "google_cse":
        return await _cse_search(query, num)
    return await _ddg_search(query, num)


@mcp.tool()
async def web_search(query: str, num: int = 6, exclude_directories: bool = False) -> dict:
    """Search web tổng quát → `{query, provider, results:[{title,url,snippet}], count, total_results}`.

    Provider (ưu tiên): Tavily (TAVILY_API_KEY) → Google CSE (SEARCH_API_KEY+GOOGLE_CSE_ID)
    → DuckDuckGo HTML (keyless).
    `exclude_directories`: bỏ SNS/directory/map (dùng cho tìm HOMEPAGE). Với research
    theo tên nên để False — Wikipedia/LinkedIn/news là nguồn ngữ cảnh hữu ích.
    `total_results` = số kết quả engine trả (trước lọc) → phân biệt "engine rỗng"
    (hết quota / key sai) vs "bị lọc hết".
    """
    provider = _search_provider()
    raw: list[dict] = []
    error = None
    try:
        raw = await _run_search(provider, query, num)
    except Exception as exc:  # noqa: BLE001
        error = str(exc)
    results = [r for r in raw if _valid_homepage(r.get("url", ""), query)] if exclude_directories else raw
    results = results[:num]
    return {
        "query": query,
        "provider": provider,
        "total_results": len(raw),
        "results": results,
        "count": len(results),
        "searched_at": _now(),
        "error": error,
    }


@mcp.tool()
async def find_company_homepage(company_name: str, address: str = "", corporate_number: str = "") -> dict:
    """Tier1 gBizINFO website → Tier2 web search fallback (Tavily/CSE/DuckDuckGo) → validate.

    Trả `{homepage_url, confidence, tier, source}` (homepage_url=None nếu không tìm thấy).
    """
    # Tier 1: gBizINFO website_url (free)
    reg = await lookup_corporate_registry(company_name=company_name, corporate_number=corporate_number)
    if reg.get("website_url") and _valid_homepage(reg["website_url"], company_name):
        return {"homepage_url": reg["website_url"], "confidence": 0.9, "tier": "registry", "source": "gbizinfo"}

    # Tier 2: web search — Tavily → CSE → DuckDuckGo (theo key khả dụng) — last resort
    provider = _search_provider()
    q = f"{company_name} {address} 公式サイト".strip()
    try:
        results = await _run_search(provider, q, 8)
        for it in results:
            link = it.get("url", "")
            if _valid_homepage(link, company_name):
                return {"homepage_url": link, "confidence": 0.6, "tier": "web", "source": provider}
    except Exception as exc:  # noqa: BLE001
        return {"homepage_url": None, "confidence": 0.0, "tier": "web", "source": provider, "error": str(exc)}

    return {"homepage_url": None, "confidence": 0.0, "tier": "none", "source": None}


if __name__ == "__main__":
    mcp.run()
