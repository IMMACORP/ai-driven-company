"""InvestigationService — agent "Điều tra": thu thập thông tin cần chạy workflow
cho company được chọn, từ internet.

Luồng mỗi company (chạy nền, KHÔNG tạo workflow — chỉ cập nhật record company):
  1. gBizINFO `lookup_corporate_registry` (theo 法人番号, thiếu thì tên) →
     ngành/従業員数/資本金/website/địa chỉ.
  2. `find_company_homepage` nếu registry chưa có website (gBizINFO → web search).
  3. `crawl_corporate_site` homepage → aggregated_text + emails + signals.
  4. Web research THEO TÊN: `web_search` (Google CSE/DuckDuckGo) → crawl top kết quả
     ngoài homepage → thêm text/emails/findings (nguồn ngoài trang chủ).
  5. LLM `investigator` trích xuất {pain_points, industry, employee_count, budget,
     timing, contact_email} từ text gộp (thiếu creds → fallback heuristic từ signals/emails).
  6. UPDATE companies: override fields + enrichment(jsonb, gồm web_findings) + status.
     status='failed' (kèm lý do) khi KHÔNG nguồn nào trả về gì — registry trượt, không
     homepage, search lỗi/rỗng; enrichment vẫn được lưu để FE hiện search_error.
     enrichment.rationale='heuristic' = LLM không tổng hợp → FE cảnh báo dữ liệu yếu.

Trạng thái per-company: investigation_status pending→running→done/failed (FE poll badge).
Không đụng fit_score/lead_temperature (do Profiler của workflow chốt).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import text

from app.core.config import settings
from app.core.database import engine
from app.llm.prompt_repo import get_prompt_or_fallback
from app.tools.mcp_client import call_mcp_tool

logger = logging.getLogger("ai_revenue.investigation")

# Số company điều tra song song (mỗi cái crawl web + LLM → giữ nhỏ, lịch sự với nguồn).
_CONCURRENCY = 3
_bg_tasks: set[asyncio.Task] = set()

# Web research theo tên: hậu tố query (ghép sau tên công ty) + số trang ngoài crawl thêm.
# "" = chỉ tên công ty (recall rộng: homepage/wiki/news); thứ 2 nhắm tín hiệu pain.
# 2 query/công ty → hợp quota CSE free (100/ngày ≈ 50 công ty/ngày).
_WEB_QUERIES = ("", "課題 DX 業務効率化")
_MAX_WEB_PAGES = 3       # số trang (ngoài homepage) crawl để lấy text
_WEB_PAGE_CHARS = 8000   # cap ký tự mỗi trang web ngoài
_MAX_FINDINGS = 8        # số finding lưu vào enrichment (hiển thị FE)

_EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "website": {"type": ["string", "null"]},
        "contact_email": {"type": ["string", "null"]},
        "budget": {"type": ["string", "null"]},
        "employee_count": {"type": ["integer", "null"]},
        "founded_year": {"type": ["integer", "null"]},
        "industry": {"type": ["string", "null"]},
        "timing": {"type": ["string", "null"]},
        "pain_points": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "website", "contact_email", "budget", "employee_count",
        "founded_year", "industry", "timing", "pain_points",
    ],
    "additionalProperties": False,
}

# Web search trả về nhiều công ty trùng/gần tên (求人サイト, 同名他社…) → prompt phải bắt
# LLM chốt danh tính bằng 法人番号 + 住所 trước, rồi mới rút trường. Không có căn cứ → null.
_EXTRACT_FALLBACK = """あなたは日本のB2B営業リサーチャーです。Web検索・企業サイト・登記情報の断片から、対象企業1社の情報を統合します。

## 対象企業の同定（最重要）
入力の `target` が対象企業です。検索結果には同名・類似名の別会社、求人サイト、ポータル、まとめサイトが混ざります。
- `target.corporate_number`（法人番号）が一致する情報を最優先で採用する。
- 法人番号が本文に無い場合は `target.company_name` の完全一致 + `target.address`（都道府県・市区町村）で判定する。
- 別会社・別事業所の情報だと判断したら、その情報は一切使わない（混ぜない）。

## 抽出する項目
- website: 対象企業の公式サイトのトップページURL（https://example.co.jp/ の形）。求人サイト（マイナビ・リクナビ・求人ボックス等）、SNS、ポータル、まとめサイト、ニュース記事のURLは website ではない。公式サイトが特定できなければ null。
- contact_email: 問い合わせ用メールアドレス（info@ / contact@ / inquiry@ / soumu@ 等）。`email_candidates` に対象企業のドメインのものがあればそれを優先。本文・候補のどこにも実在しなければ null（絶対に創作しない）。
- budget: 資本金。本文の表記をそのまま短く（例「資本金 5,000万円」「1億円」）。
- employee_count: 従業員数（整数のみ。「約370名」→ 370。連結/単体があれば単体を優先）。
- founded_year: 設立年（西暦4桁の整数。「昭和35年」等は西暦に換算）。
- industry: 事業内容を表す業種（短い日本語）。
- timing: 導入検討時期の手がかり（新工場・DX計画・システム更新予定など）。無ければ null。
- pain_points: 業務上の課題を日本語の短文で最大5件（FAX・Excel手入力・紙・属人化・在庫/受発注の非効率・多拠点連携・人手不足 等）。本文から読み取れる具体的な課題のみ。

## ルール
- 捏造禁止。本文・候補に根拠がある項目だけ埋め、根拠が無い項目は null（pain_points は空配列）。
- 推測が必要な場合は採用しない。曖昧なら null。
- 出力は JSON のみ。"""

# Map tín hiệu keyword (từ scraper.signals.found_keywords) → pain phrase khi không có LLM.
_KEYWORD_PAIN = {
    "FAX": "FAX業務の手作業",
    "Excel": "Excel手入力・管理",
    "手入力": "手入力によるミス",
    "在庫": "在庫管理の課題",
    "受注": "受発注業務の非効率",
    "オンプレ": "オンプレ・レガシー環境",
}


def _spawn_bg(coro) -> None:
    task = asyncio.create_task(coro)
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)


def _llm_available() -> bool:
    # Cùng heuristic với profiler/engagement.
    return bool(settings.aws_access_key_id) or settings.app_env != "local"


def _s(v: Any) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def _as_int(v: Any) -> int | None:
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _year(v: Any) -> int | None:
    """Trích năm (4 chữ số) từ ngày thành lập gBizINFO (vd '1985-04-01', '1985年4月')."""
    if v is None:
        return None
    import re as _re

    m = _re.search(r"(1[89]\d{2}|20\d{2})", str(v))
    if not m:
        return None
    y = int(m.group(1))
    return y if 1800 <= y <= 2100 else None


def _capital_str(capital_yen: Any) -> str | None:
    """gBizINFO 資本金 (số yên) → chuỗi ngân sách đọc được ('資本金 5,000万円')."""
    n = _as_int(capital_yen)
    if not n or n <= 0:
        return None
    if n >= 100_000_000:
        oku = n / 100_000_000
        return f"資本金 {oku:.10g}億円"
    if n >= 10_000:
        return f"資本金 {n // 10_000:,}万円"
    return f"資本金 {n:,}円"


# Local-part hay dùng cho hộp thư liên hệ, xếp theo độ ưu tiên khi phải tự chọn.
_CONTACT_LOCALS = ("info", "contact", "inquiry", "otoiawase", "toiawase", "soumu", "sales", "office", "mail")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}")


def _pick_email(llm_email: str | None, candidates: list[str], *, text: str = "", website: str | None = None) -> str | None:
    """Chốt 1 email liên hệ — CHỐNG BỊA: email của LLM chỉ được nhận khi nó thật sự xuất hiện
    trong danh sách đã crawl hoặc trong text nguồn. Không có thì tự chọn từ danh sách thật,
    ưu tiên cùng domain với website rồi tới local-part kiểu info@/contact@.
    """
    cands = list(dict.fromkeys(c.strip().lower() for c in candidates if c and "@" in c))
    if llm_email:
        e = llm_email.strip().lower()
        if _EMAIL_RE.fullmatch(e) and (e in cands or e in text.lower()):
            return e
    if not cands:
        return None
    site_host = _host(website).removeprefix("www.")

    def rank(c: str) -> tuple[int, int]:
        local, _, domain = c.partition("@")
        same_site = 0 if (site_host and domain.removeprefix("www.").endswith(site_host)) else 1
        pref = next((i for i, p in enumerate(_CONTACT_LOCALS) if local.startswith(p)), len(_CONTACT_LOCALS))
        return (same_site, pref)

    return sorted(cands, key=rank)[0]


def _host(url: str | None) -> str:
    if not url:
        return ""
    try:
        return urlparse(url).netloc.lower()
    except Exception:  # noqa: BLE001
        return ""


def _industry_str(label: Any) -> str | None:
    """gBizINFO business_summary có thể là str hoặc list → gộp về str."""
    if isinstance(label, (list, tuple)):
        label = "、".join(str(x) for x in label if x)
    return _s(label)


class InvestigationService:
    async def start_investigation(self, company_ids: list[str]) -> dict[str, Any]:
        """Đánh dấu pending các company hợp lệ + spawn 1 bg task xử lý cả lô (trả về ngay)."""
        if not company_ids:
            return {"queued": 0, "company_ids": []}
        valid = await self._mark_pending(company_ids)
        if valid:
            _spawn_bg(self._run_batch(valid))
        return {"queued": len(valid), "company_ids": valid}

    async def investigate_batch(
        self,
        company_ids: list[str],
        *,
        on_done: Callable[[str], Awaitable[None]] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> int:
        """Điều tra 1 lô company và ĐỢI tới khi xong — trả số company đã điều tra.

        Khác `start_investigation` (chạy nền, trả ngay): bước investigate của scan job nằm
        TRONG job đó, nên job chỉ được chốt 'completed' khi điều tra xong. `on_done` gọi sau
        mỗi company → job cập nhật số đếm realtime; `should_stop` → bỏ phần còn lại (company
        chưa chạy giữ nguyên investigation_status='pending', điều tra lại được từ trang Công ty).
        """
        if not company_ids:
            return 0
        valid = await self._mark_pending(company_ids)
        if not valid:
            return 0
        done = 0
        sem = asyncio.Semaphore(_CONCURRENCY)

        async def _guarded(cid: str) -> None:
            nonlocal done
            async with sem:
                if should_stop and should_stop():
                    return
                await self._investigate_one(cid)
                done += 1
                if on_done:
                    await on_done(cid)

        await asyncio.gather(*(_guarded(cid) for cid in valid))
        return done

    async def _mark_pending(self, company_ids: list[str]) -> list[str]:
        """Đưa company về hàng đợi điều tra; trả các id thật sự tồn tại."""
        async with engine.begin() as conn:
            rows = (
                await conn.execute(
                    text(
                        """
                        UPDATE companies
                        SET investigation_status = 'pending', investigation_error = NULL
                        WHERE company_id = ANY(CAST(:ids AS uuid[]))
                        RETURNING company_id
                        """
                    ),
                    {"ids": company_ids},
                )
            ).all()
        return [str(r[0]) for r in rows]

    async def _run_batch(self, company_ids: list[str]) -> None:
        sem = asyncio.Semaphore(_CONCURRENCY)

        async def _guarded(cid: str) -> None:
            async with sem:
                await self._investigate_one(cid)

        await asyncio.gather(*(_guarded(cid) for cid in company_ids))

    async def _set_status(self, company_id: str, status: str, error: str | None = None) -> None:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "UPDATE companies SET investigation_status = :st, investigation_error = :err "
                    "WHERE company_id = CAST(:cid AS uuid)"
                ),
                {"st": status, "err": error, "cid": company_id},
            )

    async def _log_event(
        self,
        company_id: str,
        company_name: str | None,
        event_type: str,
        level: str,
        summary: str,
        detail: dict[str, Any] | None = None,
    ) -> None:
        """Ghi 1 event điều tra vào investigation_events (→ audit log category 'investigation').

        Log lỗi không được làm hỏng điều tra → nuốt exception (chỉ warning).
        """
        try:
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        """
                        INSERT INTO investigation_events
                            (company_id, company_name, event_type, level, summary, detail)
                        VALUES (CAST(:cid AS uuid), :name, :et, :lvl, :summary, CAST(:detail AS jsonb))
                        """
                    ),
                    {
                        "cid": company_id,
                        "name": company_name,
                        "et": event_type,
                        "lvl": level,
                        "summary": summary[:500],
                        "detail": json.dumps(detail or {}, ensure_ascii=False, default=str),
                    },
                )
        except Exception:  # noqa: BLE001
            logger.warning("investigation_events insert failed (%s) for %s", event_type, company_id)

    async def _investigate_one(self, company_id: str) -> None:
        name = ""  # giữ ngoài try để except log được tên khi lỗi sớm
        try:
            await self._set_status(company_id, "running")
            async with engine.connect() as conn:
                row = (
                    await conn.execute(
                        text(
                            "SELECT company_name, corporate_number, address "
                            "FROM companies WHERE company_id = CAST(:cid AS uuid)"
                        ),
                        {"cid": company_id},
                    )
                ).mappings().first()
            if not row:
                return  # company đã bị xóa giữa chừng
            name = row["company_name"] or ""
            corp = row["corporate_number"] or ""
            address = row["address"] or ""
            await self._log_event(company_id, name, "investigation.started", "info", f"調査開始: {name}")

            # 1. gBizINFO registry
            reg = await self._registry(name, corp)
            # 2. homepage (registry website → find_company_homepage).
            # find_company_homepage fallback dùng web search (Tavily) → chỉ gọi khi bật.
            homepage = _s(reg.get("website_url"))
            if not homepage and settings.web_search_enabled:
                hp = await call_mcp_tool(
                    "japan-corp-api",
                    "find_company_homepage",
                    {"company_name": name, "address": address, "corporate_number": corp},
                )
                homepage = _s(hp.get("homepage_url")) if isinstance(hp, dict) else None
            # 3. crawl homepage
            crawl = await self._crawl(homepage) if homepage else {}
            aggregated = crawl.get("aggregated_text", "")
            emails = crawl.get("emails", []) or []
            signals = crawl.get("signals", {}) or {}

            # 3b. Web research THEO TÊN (bổ sung nguồn ngoài homepage)
            web = await self._web_research(name, homepage)
            web_text = web.get("text", "")
            web_findings = web.get("findings", []) or []
            # Gộp email (homepage trước, giữ thứ tự, bỏ trùng).
            all_emails = list(dict.fromkeys([*emails, *(web.get("emails") or [])]))

            # 4. extract (LLM → fallback heuristic) từ text gộp homepage + web.
            # Cân bằng phần đóng góp để text web không bị cắt hết khi homepage dài.
            research_text = "\n\n".join(
                t for t in (aggregated[:9000], web_text[:7000]) if t
            )
            # LLM cần cả DANH TÍNH (chốt đúng công ty giữa kết quả search lẫn lộn) lẫn
            # NGUYÊN LIỆU (registry/findings/text/email ứng viên) — [prompt investigator].
            target = {"company_name": name, "corporate_number": corp or None, "address": address or None}
            context = {
                "registry": {
                    "website_url": _s(reg.get("website_url")),
                    "capital_yen": reg.get("capital_yen"),
                    "employee_count_est": _as_int(reg.get("employee_count_est")),
                    "incorporation_date": _s(reg.get("incorporation_date")),
                    "industry_label": _industry_str(reg.get("industry_label")),
                    "address": _s(reg.get("address")),
                } if reg.get("found") else None,
                "crawled_homepage": homepage,
                "search_results": [
                    {"title": f.get("title"), "url": f.get("url"), "snippet": f.get("snippet")}
                    for f in web_findings
                ],
                "email_candidates": all_emails,
                "website_text": research_text,
            }
            extracted, used_llm = await self._extract(target, context, signals, all_emails)

            # 4b. LLM chốt website khác trang đã crawl (thường vì find_company_homepage trúng
            # trang tuyển dụng/portal) → crawl lại trang chính thức để lấy email + text thật.
            website = extracted.get("website") or homepage
            if website and _host(website) != _host(homepage):
                extra = await self._crawl(website)
                extra_emails = extra.get("emails", []) or []
                if extra_emails:
                    all_emails = list(dict.fromkeys([*extra_emails, *all_emails]))
                if not signals.get("found_keywords") and extra.get("signals"):
                    signals = extra["signals"]
                logger.info(
                    "investigate '%s': LLM chốt website %s (khác homepage %s) → crawl thêm, %d email",
                    name, website, homepage, len(extra_emails),
                )

            # 5. Ghép & lưu
            industry = extracted.get("industry") or _industry_str(reg.get("industry_label"))
            employee = extracted.get("employee_count")
            if employee is None:
                employee = _as_int(reg.get("employee_count_est"))
            # Email của LLM phải có thật trong ứng viên đã crawl (chống bịa) → nếu không,
            # lấy email ưu tiên theo local-part (info@/contact@…) từ danh sách thật.
            contact_email = _pick_email(
                extracted.get("contact_email"), all_emails, text=research_text, website=website
            )
            # Ngân sách = 資本金 (LLM đọc từ 会社概要; không có thì lấy từ gBizINFO).
            budget = extracted.get("budget") or _capital_str(reg.get("capital_yen"))
            founded_year = extracted.get("founded_year") or _year(reg.get("incorporation_date"))

            enrichment = {
                # Trang chủ chốt lại theo LLM (find_company_homepage hay trúng portal/tuyển dụng).
                "homepage_url": website or homepage,
                "contact_email": contact_email,
                "contact_channel": "email" if contact_email else ("form" if homepage else None),
                "capital_yen": reg.get("capital_yen"),
                "emails": all_emails,
                "signals": signals,
                "web_findings": web_findings,
                "search_provider": web.get("provider"),
                "search_error": web.get("error"),
                "search_engine_total": web.get("engine_total"),
                "sources": [s for s in ("gbizinfo" if reg.get("found") else None,
                                        "homepage_crawl" if aggregated else None,
                                        "web_search" if web_findings else None) if s],
                # 'heuristic' = LLM không chạy (không có text / thiếu creds / call lỗi) → dữ
                # liệu chỉ suy từ keyword. FE cảnh báo để không ai tưởng đây là kết quả điều tra thật.
                "rationale": "LLM extract" if used_llm else "heuristic",
            }

            # Không nguồn nào trả về gì (registry trượt + không homepage + search lỗi/rỗng) →
            # KHÔNG coi là 'done'. Trước đây vẫn done im lặng nên MCP chết hàng loạt mà
            # không ai biết; giờ báo failed kèm lý do để còn sửa/thử lại.
            reason = None
            if not enrichment["sources"]:
                reason = _s(web.get("error")) or (
                    "gBizINFO・ホームページ・Web検索のいずれからも情報を取得できませんでした"
                )

            pains = extracted.get("pain_points") or []
            await self._save(
                company_id,
                industry=industry,
                employee=employee,
                address=_s(reg.get("address")) or _s(address),
                corp=_s(reg.get("corporate_number")) or _s(corp),
                pains=pains,
                budget=budget,
                timing=extracted.get("timing"),
                founded_year=founded_year,
                # Trang chủ CHÍNH LÀ website công ty → ghi thẳng vào cột website (trước đây
                # chỉ nằm trong enrichment nên màn chi tiết hiện "—").
                website=website,
                enrichment=enrichment,
                # Lưu enrichment cả khi thất bại → FE hiện được search_error, không mất dấu vết.
                status="failed" if reason else "done",
                error=reason,
            )
            detail = {
                "homepage": homepage,
                "web_findings": len(web_findings),
                "pain_points": len(pains),
                "emails": len(all_emails),
                "search_provider": web.get("provider"),
                "search_engine_total": web.get("engine_total"),
                "search_error": web.get("error"),
                "sources": enrichment["sources"],
                "rationale": enrichment["rationale"],
            }
            if reason:
                await self._log_event(
                    company_id, name, "investigation.failed", "error",
                    f"調査失敗（情報源なし）: {name}", {**detail, "error": reason},
                )
            else:
                await self._log_event(
                    company_id,
                    name,
                    "investigation.completed",
                    # heuristic = điều tra chạy nhưng LLM không tổng hợp → cảnh báo ở audit log.
                    "success" if used_llm else "warning",
                    f"調査完了: {name}（発見{len(web_findings)}件・課題{len(pains)}件）"
                    + ("" if used_llm else "※ヒューリスティックのみ"),
                    detail,
                )
        except Exception as exc:  # noqa: BLE001
            logger.exception("investigate company %s failed", company_id)
            await self._set_status(company_id, "failed", error=str(exc)[:500])
            await self._log_event(
                company_id, name or None, "investigation.failed", "error",
                f"調査失敗: {name or company_id}", {"error": str(exc)[:500]},
            )

    async def _registry(self, name: str, corp: str) -> dict[str, Any]:
        args = {"corporate_number": corp} if corp else ({"company_name": name} if name else None)
        if not args:
            return {}
        res = await call_mcp_tool("japan-corp-api", "lookup_corporate_registry", args)
        return res if isinstance(res, dict) and res.get("found") else {}

    async def _crawl(self, homepage: str) -> dict[str, Any]:
        res = await call_mcp_tool("scraper", "crawl_corporate_site", {"base_url": homepage})
        return res if isinstance(res, dict) else {}

    async def _web_research(self, name: str, homepage: str | None) -> dict[str, Any]:
        """Search web theo TÊN công ty → gom findings, crawl top trang ngoài homepage.

        Trả `{findings:[{title,url,snippet}], text, emails, provider}`. findings dùng cả
        cho FE (nguồn) lẫn LLM (snippet); text là nội dung trang ngoài đã crawl.
        """
        if not name or not settings.web_search_enabled:
            return {}  # demo / tắt web search → không gọi Tavily
        home_host = _host(homepage)
        findings: list[dict[str, Any]] = []
        seen: set[str] = set()
        provider: str | None = None
        error: str | None = None
        engine_total = 0  # tổng kết quả engine trả (trước lọc) — chẩn đoán khi 0 finding
        for suffix in _WEB_QUERIES:
            query = f"{name} {suffix}".strip()
            # exclude_directories=False: research cần cả Wikipedia/LinkedIn/news.
            res = await call_mcp_tool(
                "japan-corp-api",
                "web_search",
                {"query": query, "num": 6, "exclude_directories": False},
            )
            if not isinstance(res, dict):
                continue
            provider = provider or _s(res.get("provider"))
            engine_total += int(res.get("total_results") or 0)
            if res.get("error"):
                error = _s(res.get("error"))
            for it in res.get("results", []) or []:
                url = _s(it.get("url"))
                if not url or url in seen:
                    continue
                seen.add(url)
                findings.append({
                    "title": _s(it.get("title")) or url,
                    "url": url,
                    "snippet": _s(it.get("snippet")),
                })

        # Crawl top trang KHÁC domain homepage (homepage đã crawl kỹ ở bước 3).
        to_crawl = [f for f in findings if _host(f["url"]) != home_host][:_MAX_WEB_PAGES]
        texts: list[str] = []
        emails: set[str] = set()
        for f in to_crawl:
            page = await call_mcp_tool(
                "scraper",
                "crawl_url",
                {"url": f["url"], "max_chars": _WEB_PAGE_CHARS, "include_links": True},
            )
            if not isinstance(page, dict):
                continue
            md = _s(page.get("markdown"))
            if md:
                texts.append(f"# {f['title']}\n{md}")
            for e in page.get("emails", []) or []:
                emails.add(e)

        # Snippet của mọi finding (kể cả trang không crawl) — bối cảnh thêm cho LLM.
        snippet_lines = [f"- {f['title']}: {f['snippet']}" for f in findings if f.get("snippet")]
        combined = "\n\n".join(texts)
        if snippet_lines:
            combined = (combined + "\n\n[検索スニペット]\n" + "\n".join(snippet_lines)).strip()

        # Cảnh báo khi search chạy nhưng không ra finding nào → lộ nguyên nhân ở audit.
        if provider and not findings:
            logger.warning(
                "web research '%s': provider=%s engine_total=%d findings=0 error=%s "
                "(nếu google_cse & engine_total=0 → bật 'Search entire web' cho CSE cx / kiểm tra quota)",
                name, provider, engine_total, error,
            )

        return {
            "findings": findings[:_MAX_FINDINGS],
            "text": combined,
            "emails": sorted(emails),
            "provider": provider,
            "error": error,
            "engine_total": engine_total,
        }

    async def _extract(
        self, target: dict[str, Any], context: dict[str, Any], signals: dict, emails: list[str]
    ) -> tuple[dict[str, Any], bool]:
        """Trả (fields, used_llm). `used_llm=False` = chỉ suy ra bằng keyword heuristic →
        caller ghi rationale='heuristic' để FE cảnh báo dữ liệu yếu.

        `target` = danh tính công ty (tên/法人番号/địa chỉ) để LLM chốt đúng công ty giữa
        các kết quả search lẫn lộn; `context` = nguyên liệu (registry/findings/text/email).
        """
        empty = {"website": None, "contact_email": None, "budget": None, "employee_count": None,
                 "founded_year": None, "industry": None, "timing": None, "pain_points": []}
        if context.get("website_text") and _llm_available():
            llm = await self._llm_extract(target, context)
            if llm is not None:
                return llm, True
        # Fallback heuristic từ signals + emails.
        pains = [_KEYWORD_PAIN[k] for k in signals.get("found_keywords", []) if k in _KEYWORD_PAIN]
        emp_hint = signals.get("employee_hint")  # ví dụ "50名"
        emp = None
        if isinstance(emp_hint, str):
            digits = "".join(ch for ch in emp_hint if ch.isdigit())
            emp = int(digits) if digits else None
        return {**empty, "pain_points": pains, "employee_count": emp,
                "founded_year": _year(signals.get("found_year")),
                "contact_email": emails[0] if emails else None}, False

    async def _llm_extract(self, target: dict[str, Any], context: dict[str, Any]) -> dict[str, Any] | None:
        try:
            from app.llm import client as llm

            system = await get_prompt_or_fallback("prompts.investigator.extract_v1", _EXTRACT_FALLBACK)
            user = json.dumps({"target": target, **context}, ensure_ascii=False)
            # workflow_id=None: điều tra không thuộc workflow nào (cost ghi NULL workflow_id).
            r = await llm.invoke(
                agent="investigator", system=system, user_content=user,
                output_schema=_EXTRACT_SCHEMA, workflow_id=None,
            )
            data = json.loads(r.text)
            # Chuẩn hóa kiểu về đúng schema DB.
            return {
                "website": _s(data.get("website")),
                "contact_email": _s(data.get("contact_email")),
                "budget": _s(data.get("budget")),
                "employee_count": _as_int(data.get("employee_count")),
                "founded_year": _year(data.get("founded_year")),
                "industry": _s(data.get("industry")),
                "timing": _s(data.get("timing")),
                "pain_points": [str(p) for p in (data.get("pain_points") or [])][:5],
            }
        except Exception as exc:  # noqa: BLE001
            logger.warning("investigator LLM extract failed → heuristic: %s", exc)
            return None

    async def _save(
        self,
        company_id: str,
        *,
        industry: str | None,
        employee: int | None,
        address: str | None,
        corp: str | None,
        pains: list[str],
        budget: str | None,
        timing: str | None,
        founded_year: int | None = None,
        website: str | None = None,
        enrichment: dict[str, Any],
        status: str = "done",
        error: str | None = None,
    ) -> None:
        # COALESCE(NULLIF(...)) — chỉ ghi đè khi có giá trị mới; pains chỉ ghi khi non-empty.
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    """
                    UPDATE companies SET
                        industry         = COALESCE(NULLIF(:industry, ''), industry),
                        employee_count   = COALESCE(:employee, employee_count),
                        founded_year     = COALESCE(:founded_year, founded_year),
                        address          = COALESCE(NULLIF(:address, ''), address),
                        corporate_number = COALESCE(NULLIF(:corp, ''), corporate_number),
                        website          = COALESCE(NULLIF(:website, ''), website),
                        pain_points      = CASE WHEN jsonb_array_length(CAST(:pains AS jsonb)) > 0
                                                THEN CAST(:pains AS jsonb) ELSE pain_points END,
                        budget           = COALESCE(NULLIF(:budget, ''), budget),
                        timing           = COALESCE(NULLIF(:timing, ''), timing),
                        contact_email    = COALESCE(NULLIF(:email, ''), contact_email),
                        enrichment       = CAST(:enrichment AS jsonb),
                        investigation_status = :status,
                        investigated_at  = now(),
                        investigation_error = :error
                    WHERE company_id = CAST(:cid AS uuid)
                    """
                ),
                {
                    "cid": company_id,
                    "status": status,
                    "error": error,
                    "industry": industry or "",
                    "employee": employee,
                    "founded_year": founded_year,
                    "address": address or "",
                    "corp": corp or "",
                    "website": website or "",
                    "pains": json.dumps(pains, ensure_ascii=False),
                    "budget": budget or "",
                    "timing": timing or "",
                    # Cột contact_email (hạng nhất, để list/filter) — enrichment vẫn giữ full emails[].
                    "email": _s(enrichment.get("contact_email")) or "",
                    "enrichment": json.dumps(enrichment, ensure_ascii=False, default=str),
                },
            )


# Cache quota server-side — Tavily /usage rate-limit RẤT chặt (429) và cập nhật trễ.
# Chiến lược: giữ data tốt gần nhất trong TTL dài; throttle mọi lần gọi Tavily (kể cả
# force) tối thiểu MIN_GAP để không hammer → 429. 429/lỗi → trả data cũ (stale).
_QUOTA_TTL = 600.0       # data tốt còn hạn (giây) → khỏi gọi lại
_QUOTA_MIN_GAP = 30.0    # tối thiểu giữa 2 lần THỰC gọi Tavily (kể cả nút refresh)
# good = {"_at": monotonic, "data": {...}}; attempt_at = lần gọi Tavily gần nhất (kể cả lỗi)
_quota_cache: dict[str, Any] = {"good": None, "attempt_at": None}


def _quota_base(provider: str | None) -> dict[str, Any]:
    return {"provider": provider, "enabled": True, "plan": None, "used": None, "limit": None,
            "remaining": None, "error": None, "cached": False, "stale": False}


async def get_search_quota(force: bool = False) -> dict[str, Any]:
    """Quota search còn lại — hiển thị ở màn companies (cache TTL + throttle).

    Chỉ Tavily có API usage (`GET /usage` — KHÔNG tốn credit, nhưng bị rate-limit &
    cập nhật trễ). CSE/DuckDuckGo không có endpoint đếm → remaining=None. `force`=True
    (nút refresh) bỏ qua TTL nhưng vẫn tôn trọng MIN_GAP để tránh 429.
    Trả `{provider, enabled, plan, used, limit, remaining, error, cached, stale}`.
    """
    # Web search tắt (vd nhánh demo) → không gọi Tavily, FE ẩn vùng quota.
    if not settings.web_search_enabled:
        return {**_quota_base(None), "enabled": False}

    # Không có Tavily key → không có API đếm (free, không rate-limit).
    if not settings.tavily_api_key:
        prov = "google_cse" if (settings.search_api_key and settings.google_cse_id) else "duckduckgo"
        return _quota_base(prov)

    now = asyncio.get_event_loop().time()
    good = _quota_cache["good"]
    attempt_at = _quota_cache["attempt_at"]

    # Data tốt còn hạn → trả luôn (trừ khi force).
    if not force and good and (now - good["_at"]) < _QUOTA_TTL:
        return {**good["data"], "cached": True}

    # Vừa gọi Tavily gần đây → đừng gọi lại (chống 429), trả stale nếu có.
    if attempt_at is not None and (now - attempt_at) < _QUOTA_MIN_GAP:
        if good:
            return {**good["data"], "cached": True, "stale": True}
        return {**_quota_base("tavily"), "error": "rate_limited", "cached": True, "stale": True}

    _quota_cache["attempt_at"] = now
    out = _quota_base("tavily")
    try:
        import httpx

        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as c:
            r = await c.get(
                "https://api.tavily.com/usage",
                headers={"Authorization": f"Bearer {settings.tavily_api_key}"},
            )
        if r.status_code != 200:
            if good:  # rate-limit/lỗi tạm → giữ số cũ, đánh dấu stale
                return {**good["data"], "cached": True, "stale": True}
            out["error"] = "rate_limited" if r.status_code == 429 else f"HTTP {r.status_code}"
            return out
        acc = (r.json() or {}).get("account", {}) or {}
        used = acc.get("plan_usage")
        limit = acc.get("plan_limit")
        out["plan"] = acc.get("current_plan")
        out["used"] = used
        out["limit"] = limit
        if isinstance(used, (int, float)) and isinstance(limit, (int, float)):
            out["remaining"] = max(0, int(limit) - int(used))
    except Exception as exc:  # noqa: BLE001
        if good:
            return {**good["data"], "cached": True, "stale": True}
        out["error"] = str(exc)[:200]
        return out

    _quota_cache["good"] = {"_at": now, "data": out}
    return out


investigation_service = InvestigationService()
