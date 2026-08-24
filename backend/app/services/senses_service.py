"""SensesService — chạy scan gBizINFO/houjin / import Excel ở background, track job.

Ghi `senses_scan_jobs` (pending→running→completed/failed/cancelled) + `stage`
(crawl → investigate → done) và số đếm (leads / companies_created / companies_investigated
/ workflows_spawned) để Console vẽ flow realtime.

- Scan → `run_senses_batch(create_workflows=False, investigate=True)`: tạo company rồi
  điều tra web. KHÔNG chấm điểm, KHÔNG tạo workflow (2 bước đó do người dùng khởi động
  sau ở trang Công ty → HITL duyệt).
- Excel import → spawn workflow như cũ.

[06 § Agents API], [11-lead-sources].
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from uuid import uuid4

from sqlalchemy import text

from app.core.config import settings
from app.core.database import engine
from app.graph.senses_batch import run_senses_batch
from app.tools.internal.dedupe import load_scan_skip_index
from app.tools.internal.excel_loader import load_excel_leads
from app.tools.mcp_client import call_mcp_tool

logger = logging.getLogger("ai_revenue.senses")

# Trần số trang/1 (pref|seed) khi sweep. Vì sweep bỏ qua lead đã scan, nó phải lật
# đủ sâu để tìm ra lead MỚI — `max_pages` của request chỉ còn là mức sàn. Cap thật
# sự vẫn là `scan_max_companies` (đếm lead mới), chạm là dừng ngay.
_SCAN_PAGE_SAFETY = 30

_bg_tasks: set[asyncio.Task] = set()


def _spawn_bg(coro) -> None:
    task = asyncio.create_task(coro)
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)


class SensesService:
    # job_id được yêu cầu dừng — vòng sweep & spawn kiểm tra hợp tác (cooperative cancel).
    _cancel_requests: set[str] = set()

    def _is_cancelled(self, job_id: str) -> bool:
        return job_id in self._cancel_requests

    async def _create_job(self, platforms: list[str]) -> str:
        job_id = str(uuid4())
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    """
                    INSERT INTO senses_scan_jobs (job_id, status, platforms, started_at)
                    VALUES (CAST(:jid AS uuid), 'running', :platforms, now())
                    """
                ),
                {"jid": job_id, "platforms": platforms},
            )
        return job_id

    async def _finish_job(
        self, job_id: str, stats: dict[str, Any], error: str | None = None, cancelled: bool = False
    ) -> None:
        status = "cancelled" if cancelled else ("failed" if error else "completed")
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    """
                    UPDATE senses_scan_jobs SET
                        status = CAST(:status AS scan_job_status),
                        leads_found = :found,
                        companies_created = :created,
                        companies_investigated = :investigated,
                        workflows_spawned = :spawned,
                        stage = :stage,
                        error_message = :err,
                        completed_at = now()
                    WHERE job_id = CAST(:jid AS uuid)
                    """
                ),
                {
                    "jid": job_id,
                    "status": status,
                    "found": stats.get("leads_found", 0),
                    "created": stats.get("companies_created", 0),
                    "investigated": stats.get("companies_investigated", 0),
                    "spawned": stats.get("workflows_spawned", 0),
                    # Dừng/lỗi giữa chừng → giữ bước đang dở (FE vẽ đúng chỗ tắc).
                    "stage": stats.get("stage") or ("done" if status == "completed" else None),
                    "err": error,  # cancelled → null (badge 'đã dừng' đủ, tránh hiện đỏ như lỗi)
                },
            )

    async def _update_progress(self, job_id: str, counters: dict[str, Any]) -> None:
        """Cập nhật số đếm + bước hiện tại khi job đang chạy (job vẫn 'running') → FE poll
        thấy リード/企業/調査 tăng dần realtime và biết đang crawl hay investigate."""
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    """
                    UPDATE senses_scan_jobs SET
                        leads_found = :found,
                        companies_created = :created,
                        companies_investigated = :investigated,
                        workflows_spawned = :spawned,
                        stage = :stage
                    WHERE job_id = CAST(:jid AS uuid)
                    """
                ),
                {
                    "jid": job_id,
                    "found": counters.get("leads_found", 0),
                    "created": counters.get("companies_created", 0),
                    "investigated": counters.get("companies_investigated", 0),
                    "spawned": counters.get("workflows_spawned", 0),
                    "stage": counters.get("stage"),
                },
            )

    async def _run(
        self,
        job_id: str,
        candidates_coro,
        source_platform: str,
        criteria_key: str | None = None,
        *,
        create_workflows: bool = True,
        investigate: bool = False,
        cap: int | None = None,
    ) -> None:
        try:
            candidates = await candidates_coro
            # Trần số công ty / lần scan: số người dùng nhập ở Console, không có thì
            # trần mặc định ([config.scan_max_companies]; nhánh demo=5).
            cap = cap or settings.scan_max_companies
            if cap and len(candidates) > cap:
                logger.info("scan job %s: cắt %d→%d công ty (trần/lần scan)", job_id, len(candidates), cap)
                candidates = candidates[:cap]
            # Người dùng dừng ngay trong lúc sweep candidates → không tạo gì cả.
            if self._is_cancelled(job_id):
                await self._finish_job(job_id, {"leads_found": 0}, cancelled=True)
                return

            async def _progress(counters: dict[str, Any]) -> None:
                await self._update_progress(job_id, counters)

            stats = await run_senses_batch(
                candidates,
                source_platform=source_platform,
                criteria_key=criteria_key,
                create_workflows=create_workflows,
                investigate=investigate,
                on_progress=_progress,
                should_stop=lambda: self._is_cancelled(job_id),
            )
            await self._finish_job(job_id, stats, cancelled=self._is_cancelled(job_id))
        except Exception as exc:  # noqa: BLE001
            logger.exception("senses job %s failed", job_id)
            await self._finish_job(job_id, {}, error=str(exc))
        finally:
            self._cancel_requests.discard(job_id)

    # ── Excel import ──
    async def start_excel_import(
        self,
        *,
        file_path: str | None,
        s3_uri: str | None,
        sheet: str | None,
        mapping: dict | None,
        criteria_key: str | None = None,
    ) -> str:
        job_id = await self._create_job(["excel"])

        async def _load() -> list[dict]:
            leads = load_excel_leads(file_path=file_path, s3_uri=s3_uri, sheet=sheet, mapping=mapping)
            # Token duy nhất cho MỖI lần import → raw_lead_id khác lần trước, nên
            # dedupe (source, raw_lead_id) không skip: re-import luôn tạo workflow
            # mới. Trùng tên → WorkflowService gắn hậu tố "(ngày update: yyyymmdd)".
            batch = uuid4().hex[:8]
            for i, lead in enumerate(leads):
                lead["raw_lead_id"] = f"XLS-{i+1}-{batch}"
            return leads

        _spawn_bg(self._run(job_id, _load(), "excel", criteria_key))
        return job_id

    # ── houjin scan ──
    async def start_houjin_scan(
        self,
        *,
        kind: str,
        pref_names: list[str] | None,
        city_name: str | None,
        max_pages: int,
        criteria_key: str | None = None,
        limit: int | None = None,
    ) -> str:
        # Cost circuit breaker: chạm trần ngày → tạm dừng Senses scan ([08 §3])
        from app.api.sse import broker
        from app.graph.state import make_event
        from app.llm.cost import budget_state
        from app.llm.criteria_repo import DEFAULT_KEY, get_criteria

        cost = await budget_state()
        if cost["breaker"]:
            await broker.publish(make_event("budget.breaker", "system", node="senses_scan", **cost))
            raise RuntimeError(f"budget breaker tripped: daily {cost['daily_spent_jpy']}/{cost['daily_cap_jpy']} JPY")

        # location (tỉnh/thành) lấy từ bộ tiêu chí khi caller không truyền cụ thể ([12 §3]).
        config = await get_criteria(criteria_key or DEFAULT_KEY)
        location = config.get("location") or {}
        if not pref_names:
            pref_names = [p for p in (location.get("prefectures") or []) if p]
        if not pref_names:
            pref_names = [p.strip() for p in settings.houjin_pref_priority.split(",") if p.strip()]
        if not city_name:
            cities = [c for c in (location.get("cities") or []) if c]
            city_name = cities[0] if cities else None

        # discovery_source: houjin hiện thực đầy đủ (P1); web/all sẽ bổ sung web_search (P2).
        source = config.get("discovery_source") or "houjin"
        if source == "web":
            logger.warning(
                "criteria '%s' discovery_source=web chưa hiện thực (P2) → tạm quét houjin theo location",
                criteria_key or DEFAULT_KEY,
            )

        job_id = await self._create_job(["houjin"])
        # Số lượng người dùng nhập ở Console thắng trần mặc định — sweep dừng ngay khi đủ.
        cap = limit or settings.scan_max_companies

        async def _scan() -> list[dict]:
            # Bỏ qua công ty đã vào funnel ở lần scan trước → cap đếm lead MỚI, nên
            # lần chạy sau quét TIẾP thay vì lặp lại đúng `cap` công ty đầu nguồn.
            skip = await load_scan_skip_index("houjin")
            out: list[dict] = []
            page_cap = max(max_pages, _SCAN_PAGE_SAFETY)
            for pref in pref_names:
                for page in range(1, page_cap + 1):
                    if self._is_cancelled(job_id):
                        return out
                    res = await call_mcp_tool(
                        "japan-corp-api",
                        "search_houjin_directory",
                        {"kind": kind, "pref_name": pref, "city_name": city_name or "", "page": page},
                    )
                    companies = res.get("companies", []) if isinstance(res, dict) else []
                    for co in companies:
                        cand = {**co, "raw_lead_id": co.get("corporate_number") or co.get("company_name")}
                        if not cand["raw_lead_id"] or skip.seen(cand):
                            continue
                        skip.add(cand)
                        out.append(cand)
                        if cap and len(out) >= cap:
                            return out
                    if not (isinstance(res, dict) and res.get("has_more")):
                        break
            logger.info("houjin sweep %s: %d lead mới (nguồn đã cạn trước khi chạm cap)", job_id, len(out))
            return out

        # Scan = tìm + tạo COMPANY rồi điều tra web. Chấm điểm/tạo workflow/HITL là bước sau
        # (người dùng bấm ở trang Công ty) → create_workflows=False.
        _spawn_bg(
            self._run(job_id, _scan(), "houjin", criteria_key, create_workflows=False, investigate=True, cap=cap)
        )
        return job_id

    # ── gBizINFO scan (nguồn chính; web bổ sung thông tin thiếu ở pipeline) ──
    # Sweep tỉnh(mã JIS) × keyword ngành (dùng làm tên tìm gBizINFO). Giới hạn để
    # hợp quota free + tránh candidate quá lớn. Field thiếu (employee/設立/homepage)
    # được bổ sung ở contact_discovery + profiler/investigation (gBizINFO detail + web).
    _GBIZ_MAX_SEEDS = 6          # số keyword ngành dùng làm tên tìm (cap gọi API)
    _GBIZ_CANDIDATE_CAP = 200    # trần candidate/1 lần scan
    _GBIZ_LIMIT = 20            # số kết quả/trang gBizINFO
    _GBIZ_DEFAULT_SEEDS = ["製作所", "製造", "工業", "物流", "商事", "運輸"]

    async def start_gbizinfo_scan(
        self, *, criteria_key: str | None, max_pages: int = 1, limit: int | None = None
    ) -> str:
        from app.api.sse import broker
        from app.graph.state import make_event
        from app.llm.cost import budget_state
        from app.llm.criteria_repo import DEFAULT_KEY, get_criteria
        from app.tools.internal.jp_prefectures import to_pref_code

        cost = await budget_state()
        if cost["breaker"]:
            await broker.publish(make_event("budget.breaker", "system", node="gbizinfo_scan", **cost))
            raise RuntimeError(f"budget breaker tripped: daily {cost['daily_spent_jpy']}/{cost['daily_cap_jpy']} JPY")

        config = await get_criteria(criteria_key or DEFAULT_KEY)
        location = config.get("location") or {}
        pref_names = [p for p in (location.get("prefectures") or []) if p] or [
            p.strip() for p in settings.houjin_pref_priority.split(",") if p.strip()
        ]
        codes = [c for c in (to_pref_code(p) for p in pref_names) if c]
        domain = config.get("domain") or {}
        seeds = [s for s in (domain.get("industries") or []) if s][: self._GBIZ_MAX_SEEDS] or self._GBIZ_DEFAULT_SEEDS

        job_id = await self._create_job(["gbizinfo"])

        # Số lượng người dùng nhập ở Console thắng trần mặc định (đã chặn ≤200 ở API).
        cap = limit or min(self._GBIZ_CANDIDATE_CAP, settings.scan_max_companies or self._GBIZ_CANDIDATE_CAP)

        async def _scan() -> list[dict]:
            # `skip` gánh cả 2 vai: loại công ty đã scan ở lần trước (để cap đếm lead
            # MỚI → lần sau quét tiếp), và chống trùng giữa các (pref × seed) trong
            # cùng lần scan — thay cho set `seen` cục bộ trước đây.
            skip = await load_scan_skip_index("web")
            out: list[dict] = []
            page_cap = max(max_pages, _SCAN_PAGE_SAFETY)
            for code in codes:
                for seed in seeds:
                    for page in range(1, page_cap + 1):
                        if self._is_cancelled(job_id):
                            return out
                        res = await call_mcp_tool(
                            "japan-corp-api",
                            "search_corporate_registry",
                            {"name": seed, "prefecture": code, "page": page, "limit": self._GBIZ_LIMIT},
                        )
                        companies = res.get("companies", []) if isinstance(res, dict) else []
                        for co in companies:
                            cand = {**co, "raw_lead_id": co.get("corporate_number") or co.get("company_name")}
                            if not cand["raw_lead_id"] or skip.seen(cand):
                                continue
                            skip.add(cand)
                            out.append(cand)
                            if len(out) >= cap:
                                return out
                        if not (isinstance(res, dict) and res.get("has_more")):
                            break
            logger.info("gbizinfo sweep %s: %d lead mới (nguồn đã cạn trước khi chạm cap)", job_id, len(out))
            return out

        # source_platform='web' (registry+web) — enum sẵn có, tránh migration ALTER TYPE.
        _spawn_bg(self._run(job_id, _scan(), "web", criteria_key, create_workflows=False, investigate=True, cap=cap))
        return job_id

    # ── Dispatcher: chọn nguồn discovery theo bộ tiêu chí ──
    async def start_scan(
        self,
        *,
        criteria_key: str | None,
        kind: str,
        pref_names: list[str] | None,
        city_name: str | None,
        max_pages: int,
        limit: int | None = None,
    ) -> str:
        """Route theo `discovery_source` của profile: gbizinfo | houjin | web .

        `limit` = số công ty muốn scan lần này (Console nhập); None → trần mặc định.
        """
        from app.llm.criteria_repo import DEFAULT_KEY, get_criteria

        config = await get_criteria(criteria_key or DEFAULT_KEY)
        source = (config.get("discovery_source") or "gbizinfo").lower()
        if source == "houjin":
            return await self.start_houjin_scan(
                kind=kind,
                pref_names=pref_names,
                city_name=city_name,
                max_pages=max_pages,
                criteria_key=criteria_key,
                limit=limit,
            )
        # gbizinfo | web | all → dùng gBizINFO làm nguồn (web bổ sung ở pipeline).
        # "both" là tên cũ, giữ tương thích config đã lưu.
        if source not in ("gbizinfo", "both", "all"):
            logger.info("discovery_source=%s chưa có discovery riêng → dùng gBizINFO", source)
        return await self.start_gbizinfo_scan(criteria_key=criteria_key, max_pages=max_pages, limit=limit)

    async def request_stop(self, job_id: str) -> dict | None:
        """Yêu cầu dừng job đang chạy (cooperative). Trả job sau khi đặt cờ; None nếu không có job.

        Chỉ job 'running'/'pending' mới dừng được; đã kết thúc → trả nguyên trạng.
        """
        job = await self.get_job(job_id)
        if not job:
            return None
        if job["status"] in ("running", "pending"):
            self._cancel_requests.add(job_id)
            job["stopping"] = True
        return job

    async def get_job(self, job_id: str) -> dict | None:
        async with engine.connect() as conn:
            row = (
                await conn.execute(
                    text("SELECT * FROM senses_scan_jobs WHERE job_id = CAST(:jid AS uuid)"),
                    {"jid": job_id},
                )
            ).mappings().first()
        if not row:
            return None
        return {
            "job_id": str(row["job_id"]),
            "status": row["status"],
            "platforms": list(row["platforms"]),
            "stage": row["stage"],
            "leads_found": row["leads_found"],
            "companies_created": row["companies_created"],
            "companies_investigated": row["companies_investigated"],
            "workflows_spawned": row["workflows_spawned"],
            "error_message": row["error_message"],
            "started_at": row["started_at"].isoformat() if row["started_at"] else None,
            "completed_at": row["completed_at"].isoformat() if row["completed_at"] else None,
        }


senses_service = SensesService()
