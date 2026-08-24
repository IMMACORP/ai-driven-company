"""Senses Batch — nguồn lead → dedupe → pre-filter → contact discovery → kết cục.

Hai kết cục tùy nguồn ([05-agent-graph-flow.md § Senses Batch], [11-lead-sources.md § Funnel]):

- **Scan (gBizINFO/houjin)** — `create_workflows=False, investigate=True`: mỗi lead
  sống sót → tạo/merge 1 **company** (KHÔNG chấm điểm, KHÔNG tạo workflow), sau đó
  chạy **điều tra web** cho chính company đó (registry → homepage → web_search → LLM
  tổng hợp các trường). Tạo workflow + duyệt HITL là bước SAU, do người dùng bấm ở
  trang Công ty.
- **Excel import** — `create_workflows=True`: mỗi dòng → 1 outbound workflow như cũ
  (vào pipeline, dừng ở hitl_mail_gate). Demo #2.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from app.graph.state import now_iso
from app.tools.internal.contact_discovery import discover_contact
from app.tools.internal.dedupe import dedupe_leads, record_lead
from app.tools.internal.prefilter import prefilter_tier1, prefilter_tier2

logger = logging.getLogger("ai_revenue.senses")


def _build_discovery(lead: dict[str, Any], contact: dict[str, Any], source_platform: str) -> dict[str, Any]:
    return {
        "source_platform": source_platform,
        "raw_lead_id": lead.get("raw_lead_id"),
        "company_name": lead.get("company_name"),
        "corporate_number": lead.get("corporate_number"),
        "address": lead.get("address"),
        "directory_url": lead.get("directory_url"),
        "homepage_url": contact.get("homepage_url"),
        "contact_channel": contact.get("contact_channel"),
        "contact_email": contact.get("contact_email"),
        "contact_name": lead.get("contact"),
        # Tín hiệu Profiler lấy trực tiếp từ nguồn (Excel: cột; houjin: không có → rỗng).
        "pain_points_raw": lead.get("pain_points") or [],
        "industry": lead.get("industry"),
        "budget": lead.get("budget"),
        "timing": lead.get("timing"),
        "employee_count": lead.get("employee_count"),
        "discovered_at": now_iso(),
        "lead_temperature": "warm",
    }


async def run_senses_batch(
    candidates: list[dict[str, Any]],
    *,
    source_platform: str,
    criteria_key: str | None = None,
    create_workflows: bool = True,
    investigate: bool = False,
    on_progress: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Chạy funnel cho 1 batch candidate. Trả thống kê (leads_found/companies/spawned/...).

    `criteria_key` chọn bộ tiêu chí ICP quản lý được ([12-criteria-scan]); None →
    profile mặc định. `on_progress(counters)` (tùy chọn) được gọi sau dedupe và sau mỗi
    company/workflow để job cập nhật số đếm + bước hiện tại (`stage`) realtime.
    """
    from app.llm.criteria_repo import DEFAULT_KEY, get_criteria
    from app.services.company_service import resolve_and_merge_company
    from app.services.investigation_service import investigation_service
    from app.services.workflow_service import service  # tránh import vòng

    # Nạp 1 lần cho cả batch (tránh gọi DB mỗi lead) — prefilter đọc keyword/ngưỡng từ đây.
    config = await get_criteria(criteria_key or DEFAULT_KEY)

    # Scan (houjin/gBizINFO) → loại candidate mà công ty đã có trong DB (không tạo trùng).
    # Excel = danh sách người dùng tự tuyển → giữ nguyên (re-import cố ý, gắn hậu tố ngày).
    skip_existing = source_platform != "excel"

    tagged = [{**c, "source_platform": source_platform} for c in candidates]
    deduped = await dedupe_leads(tagged, skip_existing_companies=skip_existing)
    leads_found = len(deduped["new_leads"])

    spawned: list[str] = []
    company_ids: list[str] = []
    filtered: list[dict] = []
    failed: list[dict] = []

    counters: dict[str, Any] = {
        "leads_found": leads_found,
        "companies_created": 0,
        "companies_investigated": 0,
        "workflows_spawned": 0,
        "stage": "crawl",
    }

    async def _emit() -> None:
        if on_progress:
            await on_progress(dict(counters))

    async def _reject(lead: dict, reason: str | None) -> None:
        """Lead bị prefilter loại: ghi index (workflow_id NULL) → lần scan sau khỏi xét lại."""
        filtered.append({"company_name": lead.get("company_name"), "reason": reason})
        await record_lead(source_platform, lead["raw_lead_id"], lead.get("company_name") or "")

    # Excel = danh sách người dùng TỰ tuyển chọn (Console "Chạy workflow") → KHÔNG áp
    # funnel prefilter: mỗi dòng hợp lệ đều thành 1 workflow để số ワークフロー khớp số
    # dòng file. Scan (quét hàng loạt, nhiễu) vẫn lọc như cũ.
    apply_prefilter = source_platform != "excel"

    # Phát リード ngay sau dedupe (company/ワークフロー=0) để FE thấy số lead trước khi
    # funnel chạy xong.
    await _emit()

    stopped = False
    for lead in deduped["new_leads"]:
        # Người dùng bấm dừng → ngừng xử lý thêm (giữ những gì đã tạo).
        if should_stop and should_stop():
            stopped = True
            break
        if apply_prefilter:
            ok1, reason1 = prefilter_tier1(lead, config)
            if not ok1:
                await _reject(lead, reason1)
                continue

        # Vẫn discover contact để enrich email/homepage (Excel có sẵn thì dùng luôn).
        contact = await discover_contact(lead)
        if apply_prefilter:
            ok2, reason2 = prefilter_tier2(lead, contact_channel=contact["contact_channel"], config=config)
            if not ok2:
                # channel=none (không homepage/không kênh) → loại; email|form → đi tiếp
                await _reject(lead, reason2)
                continue

        discovery = _build_discovery(lead, contact, source_platform)
        try:
            if create_workflows:
                # channel=email → SMTP (M4); channel=form → vào pipeline, outbound đánh dấu
                # 'gửi qua form thủ công' (P1 không auto-SMTP) — [11 §3], quyết định product.
                result = await service.create_from_seed(mode="from_listing", discovery=discovery, profile_seed=None)
                workflow_id = result["workflow_id"]
                spawned.append(workflow_id)
                counters["workflows_spawned"] = len(spawned)
            else:
                # Scan: chỉ tạo/merge company (thông tin cơ bản từ gBizINFO/houjin +
                # contact discovery). Điều tra web bổ sung ở bước sau.
                workflow_id = None
                company_ids.append(await resolve_and_merge_company(discovery))
                counters["companies_created"] = len(company_ids)
        except Exception:  # noqa: BLE001
            # 1 lead hỏng không được giết cả batch. KHÔNG ghi index → lần scan sau thử lại.
            logger.exception("senses_batch[%s]: xử lý lỗi cho %s", source_platform, lead.get("company_name"))
            failed.append({"company_name": lead.get("company_name"), "raw_lead_id": lead["raw_lead_id"]})
            continue

        # Ghi index SAU khi tạo thành công → crash giữa chừng không khóa lead khỏi scan sau.
        # workflow_id=None ở nhánh scan: lead đã có kết cục (thành company) nên lần scan
        # sau bỏ qua — dedupe skip_existing_companies cũng chặn cùng công ty lần nữa.
        await record_lead(source_platform, lead["raw_lead_id"], lead.get("company_name") or "", workflow_id)
        await _emit()

    # ── Bước 2: điều tra web cho các company vừa tạo (chờ xong mới chốt job) ──
    # Cùng agent "Điều tra" của trang Công ty: registry → homepage → crawl → web_search
    # → LLM tổng hợp {pain_points, industry, employee, budget, timing, email} → UPDATE company.
    investigated = 0
    if investigate and company_ids and not stopped:
        counters["stage"] = "investigate"
        await _emit()

        async def _on_done(_company_id: str) -> None:
            nonlocal investigated
            investigated += 1
            counters["companies_investigated"] = investigated
            await _emit()

        investigated = await investigation_service.investigate_batch(
            company_ids, on_done=_on_done, should_stop=should_stop
        )
        counters["companies_investigated"] = investigated

    # Dừng giữa chừng → giữ nguyên bước đang dở (crawl|investigate) để Console vẽ đúng chỗ tắc.
    if should_stop and should_stop():
        stopped = True
    else:
        counters["stage"] = "done"
    await _emit()

    stats = {
        "leads_found": leads_found,
        "duplicates": len(deduped["duplicates"]),
        "stage": counters["stage"],
        "companies_created": len(company_ids),
        "companies_investigated": investigated,
        "workflows_spawned": len(spawned),
        "filtered": len(filtered),
        "filtered_detail": filtered[:50],
        "failed": len(failed),
        "failed_detail": failed[:50],
        "spawned_ids": spawned,
        "company_ids": company_ids,
        "stopped": stopped,
    }
    logger.info(
        "senses_batch[%s]: %s",
        source_platform,
        {k: v for k, v in stats.items() if k not in ("filtered_detail", "failed_detail", "company_ids")},
    )
    return stats
