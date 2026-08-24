"""WorkflowService — điều phối graph invoke/resume + sync `workflows` + SSE.

Một workflow = một `thread_id` = `workflow_id` (UUID). Sau mỗi invoke/resume:
1. đọc snapshot (values + next) từ checkpointer,
2. upsert hàng `workflows` (denormalize hot fields + state_snapshot),
3. publish event mới lên SSE broker (+ synthetic `hitl.requested` khi pause).
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date
from typing import Any
from uuid import uuid4

from sqlalchemy import text

from app.api.sse import broker
from app.core.database import engine
from app.graph.runtime import runtime
from app.graph.state import make_event, now_iso
from app.services.company_service import resolve_and_merge_company, sync_company_from_workflow
from app.tools.internal.normalize import normalize_company_name

logger = logging.getLogger("ai_revenue.workflow")

_HITL_NEXT = {"hitl_mail_gate": "mail", "hitl_proposal_gate": "proposal"}

# Giữ ref các task nền tạo workflow (tránh bị GC giữa chừng).
_bg_tasks: set[asyncio.Task] = set()


def _spawn(coro) -> None:
    """Chạy coroutine ở nền (fire-and-forget), giữ ref để không bị GC."""
    task = asyncio.create_task(coro)
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)


# Khóa theo workflow: các thao tác graph nền (resume/reopen) trên CÙNG 1 thread phải
# tuần tự — tránh 2 ainvoke đồng thời làm hỏng checkpointer (vd reopen chưa xong mà
# user đã Approve). Thread mới (create) không tranh chấp nhưng khóa vẫn an toàn.
_wf_locks: dict[str, asyncio.Lock] = {}


def _wf_lock(workflow_id: str) -> asyncio.Lock:
    return _wf_locks.setdefault(workflow_id, asyncio.Lock())

_UPSERT_SQL = text(
    """
    INSERT INTO workflows (
        workflow_id, thread_id, company_name, company_id, pipeline_status, current_node,
        lead_temperature, fit_score, pending_approval_type, source_platform,
        raw_lead_id, recommended_case_study_id, state_snapshot, is_interrupted, graph_version
    ) VALUES (
        CAST(:wid AS uuid), :tid, :company, CAST(:cid AS uuid),
        CAST(:status AS pipeline_status), CAST(:node AS agent_node),
        CAST(:temp AS lead_temperature), :fit,
        CAST(:pending AS approval_type), CAST(:source AS source_platform),
        :raw, :cs, CAST(:snapshot AS jsonb), :interrupted, :gver
    )
    ON CONFLICT (workflow_id) DO UPDATE SET
        company_name = EXCLUDED.company_name,
        company_id = COALESCE(EXCLUDED.company_id, workflows.company_id),
        pipeline_status = EXCLUDED.pipeline_status,
        current_node = EXCLUDED.current_node,
        lead_temperature = EXCLUDED.lead_temperature,
        fit_score = EXCLUDED.fit_score,
        pending_approval_type = EXCLUDED.pending_approval_type,
        source_platform = EXCLUDED.source_platform,
        recommended_case_study_id = EXCLUDED.recommended_case_study_id,
        state_snapshot = EXCLUDED.state_snapshot,
        is_interrupted = EXCLUDED.is_interrupted
    """
)


_SET_PROCESSING_SQL = text(
    """
    UPDATE workflows SET
        processing_status     = CAST(:status AS text),
        -- 'failed' giữ mốc bắt đầu của job vừa hỏng; NULL (xong) → xóa mốc.
        processing_started_at = CASE WHEN CAST(:status AS text) IS NULL THEN NULL
                                     WHEN CAST(:status AS text) = 'failed' THEN processing_started_at
                                     ELSE now() END,
        processing_error      = CAST(:error AS text)
    WHERE workflow_id = CAST(:wid AS uuid)
    """
)


async def _set_processing(workflow_id: str, status: str | None, error: str | None = None) -> None:
    """Đặt/xóa cờ việc nền của workflow (rewriting | sending | failed | None).

    Cờ này KHÔNG nằm trong graph state (nên `_UPSERT_SQL` không đụng tới) — chỉ để màn
    hình biết backend đang làm gì sau khi API duyệt trả 'accepted'.
    """
    async with engine.begin() as conn:
        await conn.execute(_SET_PROCESSING_SQL, {"wid": workflow_id, "status": status, "error": error})


async def get_processing(workflow_id: str) -> dict | None:
    """Cờ việc nền hiện tại của workflow — None nếu đang rảnh."""
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    """
                    SELECT processing_status, processing_started_at, processing_error
                    FROM workflows WHERE workflow_id = CAST(:wid AS uuid)
                    """
                ),
                {"wid": workflow_id},
            )
        ).mappings().first()
    if not row or not row["processing_status"]:
        return None
    started = row["processing_started_at"]
    return {
        "status": row["processing_status"],
        "started_at": started.isoformat() if started else None,
        "error": row["processing_error"],
    }


def _config(workflow_id: str) -> dict:
    return {"configurable": {"thread_id": workflow_id}}


def _derive(values: dict, nxt: tuple) -> dict:
    """Suy ra hot fields + trạng thái interrupt từ snapshot."""
    discovery = values.get("discovery", {})
    profile = values.get("profile", {})
    is_interrupted = bool(nxt)
    pending_type = None
    current_node = values.get("current_node", "ingest_lead")
    pipeline_status = values.get("pipeline_status", "discovered")

    for node in nxt or ():
        if node in _HITL_NEXT:
            pending_type = _HITL_NEXT[node]
            current_node = node
            pipeline_status = "pending_approval"
        elif node == "wait_response":
            current_node = "wait_response"
            pipeline_status = "awaiting_reply"

    return {
        # company_name giữ TÊN GỐC (sạch). Hậu tố phân biệt "(ngày update: …)" do
        # frontend ghép theo locale từ name_dedupe_date (không nướng vào cột này).
        "company": discovery.get("company_name") or "(unknown)",
        "company_id": values.get("company_id"),
        "name_dedupe_date": values.get("name_dedupe_date"),
        "status": pipeline_status,
        "node": current_node,
        "temp": discovery.get("lead_temperature"),
        "fit": profile.get("fit_score"),
        "pending": pending_type,
        "source": discovery.get("source_platform"),
        "raw": discovery.get("raw_lead_id"),
        "cs": profile.get("recommended_case_study_id"),
        "is_interrupted": is_interrupted,
    }


class WorkflowService:
    @property
    def graph(self):
        if runtime.graph is None:
            raise RuntimeError("Graph runtime chưa khởi tạo (startup chưa chạy)")
        return runtime.graph

    async def _snapshot(self, workflow_id: str):
        return await self.graph.aget_state(_config(workflow_id))

    async def _sync_and_publish(self, workflow_id: str, prev_event_count: int) -> dict:
        snap = await self._snapshot(workflow_id)
        values = snap.values
        nxt = tuple(snap.next or ())
        derived = _derive(values, nxt)

        async with engine.begin() as conn:
            await conn.execute(
                _UPSERT_SQL,
                {
                    "wid": workflow_id,
                    "tid": values.get("thread_id", workflow_id),
                    "company": derived["company"],
                    "cid": derived["company_id"],
                    "status": derived["status"],
                    "node": derived["node"],
                    "temp": derived["temp"],
                    "fit": derived["fit"],
                    "pending": derived["pending"],
                    "source": derived["source"],
                    "raw": derived["raw"],
                    "cs": derived["cs"],
                    "snapshot": json.dumps(values, default=str, ensure_ascii=False),
                    "interrupted": derived["is_interrupted"],
                    "gver": runtime.graph_version,
                },
            )
            for event in values.get("events", [])[prev_event_count:]:
                await conn.execute(
                    text(
                        """
                        INSERT INTO workflow_events (workflow_id, event_type, payload)
                        VALUES (CAST(:wid AS uuid), :etype, CAST(:payload AS jsonb))
                        """
                    ),
                    {
                        "wid": workflow_id,
                        "etype": event.get("type", "unknown"),
                        "payload": json.dumps(event, default=str, ensure_ascii=False),
                    },
                )

        # Reducer đồng bộ state workflow → company (override + append + fit/temp).
        await sync_company_from_workflow(derived["company_id"], values)

        # publish event mới + synthetic hitl.requested
        for event in values.get("events", [])[prev_event_count:]:
            await broker.publish(event)
        if derived["pending"] == "mail":
            await broker.publish(
                make_event(
                    "hitl.requested",
                    workflow_id,
                    node="hitl_mail_gate",
                    approval_type="mail",
                    company_name=derived["company"],
                    preview_snippet=(values.get("outreach", {}).get("subject_line") or "")[:80],
                )
            )
        return {**derived, "values": values, "next": nxt}

    async def _ensure_workflow_row(self, workflow_id: str, discovery: dict, company_id: str | None) -> None:
        """Chèn stub `workflows` trước khi chạy graph.

        Node LLM ghi `node_traces` (FK → workflows.workflow_id) *trong* lúc
        `graph.ainvoke`, nhưng hàng `workflows` đầy đủ chỉ upsert sau khi invoke
        xong → thiếu hàng này thì record_cost fail FK và trace không lưu.
        """
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    """
                    INSERT INTO workflows (workflow_id, thread_id, company_name, company_id, source_platform, raw_lead_id)
                    VALUES (CAST(:wid AS uuid), :tid, :company, CAST(:cid AS uuid), CAST(:source AS source_platform), :raw)
                    ON CONFLICT (workflow_id) DO NOTHING
                    """
                ),
                {
                    "wid": workflow_id,
                    "tid": workflow_id,
                    "company": discovery.get("company_name") or "(unknown)",
                    "cid": company_id,
                    "source": discovery.get("source_platform") or "manual",
                    "raw": discovery.get("raw_lead_id"),
                },
            )

    async def _resolve_dedupe_date(self, company_name: str | None) -> str | None:
        """Trả 'yyyymmdd' nếu tên công ty (đã chuẩn hóa) TRÙNG với một workflow khác
        (chưa archive) → dùng làm mốc phân biệt trong danh sách; None nếu chưa trùng.

        So khớp bằng normalize_company_name (bỏ 株式会社/khoảng trắng/hoa-thường),
        đối chiếu tên GỐC của workflow đang có (company_name trong DB luôn sạch nên
        không cần strip hậu tố). Hậu tố hiển thị do frontend ghép theo locale.
        """
        norm = normalize_company_name((company_name or "").strip())
        if not norm:
            return None
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        """
                        SELECT COALESCE(state_snapshot->'discovery'->>'company_name', company_name) AS cn
                        FROM workflows WHERE archived_at IS NULL
                        """
                    )
                )
            ).all()
        if any(normalize_company_name(r[0] or "") == norm for r in rows):
            return f"{date.today():%Y%m%d}"
        return None

    # ── Public API ──
    async def create_from_seed(
        self, *, mode: str, discovery: dict, profile_seed: dict | None,
        company_id: str | None = None, background: bool = False,
    ) -> dict:
        workflow_id = str(uuid4())
        # Resolve/merge company (thực thể độc lập) theo tên+địa chỉ TRƯỚC khi tạo
        # workflow → cùng company không nhân bản record; workflow vẫn tạo mới.
        # `company_id` truyền sẵn (tạo từ company có sẵn) → gắn thẳng, KHÔNG resolve
        # lại theo identity (tránh nhân bản khi address được điều tra bổ sung sau).
        if company_id is None:
            company_id = await resolve_and_merge_company(discovery)
        initial: dict[str, Any] = {
            "workflow_id": workflow_id,
            "thread_id": workflow_id,
            "company_id": company_id,
            "mode": mode,
            "discovery": discovery,
            "events": [],
            "errors": [],
        }
        # Mốc ngày phân biệt khi trùng tên. Tính TRƯỚC khi chèn stub của chính
        # workflow này → không tự so trùng với bản thân. Chỉ set khi thực sự trùng.
        dedupe_date = await self._resolve_dedupe_date(discovery.get("company_name"))
        if dedupe_date:
            initial["name_dedupe_date"] = dedupe_date
        if profile_seed is not None:
            initial["profile_seed"] = profile_seed

        # Row đã tồn tại NGAY → workflow hiện ở list tức thì; graph (nhiều node LLM) chạy sau.
        await self._ensure_workflow_row(workflow_id, discovery, company_id)

        if background:
            _spawn(self._invoke_new(workflow_id, initial))
            # Trạng thái khởi tạo để FE hiển thị ngay (graph nền sẽ cập nhật + phát SSE).
            return {
                "workflow_id": workflow_id, "status": "accepted", "node": "ingest_lead",
                "pending": None, "is_interrupted": False, "fit": None,
                "name_dedupe_date": initial.get("name_dedupe_date"),
            }

        await self.graph.ainvoke(initial, _config(workflow_id))
        result = await self._sync_and_publish(workflow_id, prev_event_count=0)
        return {"workflow_id": workflow_id, **result}

    async def _invoke_new(self, workflow_id: str, initial: dict) -> None:
        """Chạy graph cho workflow mới ở nền (từ create_from_seed background)."""
        try:
            async with _wf_lock(workflow_id):
                await self.graph.ainvoke(initial, _config(workflow_id))
                await self._sync_and_publish(workflow_id, prev_event_count=0)
        except Exception as exc:  # noqa: BLE001
            logger.exception("create_from_seed background failed: %s", workflow_id)
            await broker.publish(make_event("workflow.error", workflow_id, node="ingest_lead", error=str(exc)[:300]))

    # ── Tạo workflow từ company đã chọn (dùng data đã điều tra) ──
    @staticmethod
    def _discovery_from_company(row: dict[str, Any]) -> dict[str, Any]:
        """Dựng discovery cho create_from_seed từ 1 record company + enrichment.

        `address` được thêm để resolve_and_merge_company khớp identity_key → workflow
        gắn vào ĐÚNG company (không nhân bản). Ngành '不明' bỏ qua để Profiler tự suy.
        `lead_temperature` ép về warm nếu không phải hot/warm → chắc chắn vào Profiler.
        """
        enr = row.get("enrichment") or {}
        cid = str(row["company_id"])
        industry = row.get("industry")
        temp = row.get("lead_temperature")
        contact_email = enr.get("contact_email")
        contact_channel = enr.get("contact_channel") or ("email" if contact_email else None)
        return {
            "source_platform": "web",
            "raw_lead_id": f"COMPANY-{cid[:8]}-{uuid4().hex[:6]}",
            "company_name": row["company_name"],
            "corporate_number": row.get("corporate_number") or None,
            "address": row.get("address") or None,
            "homepage_url": enr.get("homepage_url"),
            "contact_channel": contact_channel,
            "contact_email": contact_email,
            "pain_points_raw": list(row.get("pain_points") or []),
            "industry": industry if industry and industry != "不明" else None,
            "budget": row.get("budget"),
            "timing": row.get("timing"),
            "employee_count": row.get("employee_count"),
            "lead_temperature": temp if temp in ("hot", "warm") else "warm",
        }

    async def create_from_companies(self, company_ids: list[str]) -> dict[str, Any]:
        """Tạo workflow cho các company đã chọn ở nền (mỗi workflow chạy graph tới HITL).

        Trả ngay {queued}; workflow xuất hiện dần ở /workflows và company.workflow_count
        tăng. Chạy tuần tự (graph invoke nặng LLM) để không quá tải.
        """
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        """
                        SELECT company_id, company_name, corporate_number, address, industry,
                               pain_points, budget, timing, employee_count, lead_temperature, enrichment
                        FROM companies WHERE company_id = ANY(CAST(:ids AS uuid[]))
                        """
                    ),
                    {"ids": company_ids},
                )
            ).mappings().all()
        # Giữ (company_id, discovery) để gắn workflow vào ĐÚNG company có sẵn.
        jobs = [(str(r["company_id"]), self._discovery_from_company(dict(r))) for r in rows]
        if jobs:
            task = asyncio.create_task(self._run_create_batch(jobs))
            _bg_tasks.add(task)
            task.add_done_callback(_bg_tasks.discard)
        return {"queued": len(jobs)}

    async def _run_create_batch(self, jobs: list[tuple[str, dict[str, Any]]]) -> None:
        for company_id, discovery in jobs:
            try:
                await self.create_from_seed(
                    mode="manual_discovery", discovery=discovery, profile_seed=None, company_id=company_id
                )
            except Exception:  # noqa: BLE001
                logger.exception("create workflow from company %s failed", discovery.get("company_name"))

    async def reopen_mail(self, workflow_id: str, *, background: bool = False) -> dict:
        """Mở lại 1 workflow ĐÃ GỬI về cổng duyệt mail (hitl_mail_gate) để sửa + gửi lại.

        Graph P1 đã END sau outbound → định vị lại về trước hitl_mail_gate bằng
        aupdate_state(as_node='keigo_copywriter') (giữ nguyên nội dung outreach) rồi
        ainvoke để dừng tại interrupt. reopen_count++ → compliance_guard sinh
        idempotency_key mới nên lần duyệt kế sẽ GỬI THẬT (không dedup).
        FE sau đó vào Mail Review sửa subject/body/người nhận rồi Approve → gửi lại.
        """
        async with _wf_lock(workflow_id):
            snap = await self._snapshot(workflow_id)
            if not snap.values:
                return {"workflow_id": workflow_id, "status": "not_found"}
            if snap.next:
                # Đang interrupt sẵn (vd đang chờ duyệt) → không cần mở lại.
                return {"workflow_id": workflow_id, "status": "already_open"}
            prev_count = len(snap.values.get("events", []))

            outreach = dict(snap.values.get("outreach", {}))
            outreach["reopen_count"] = int(outreach.get("reopen_count", 0)) + 1
            outreach["revision_count"] = 0
            approvals = dict(snap.values.get("approvals", {}))
            approvals["mail_status"] = "pending"
            approvals["approval_version"] = int(approvals.get("approval_version", 1)) + 1
            patch = {"outreach": outreach, "approvals": approvals}

            # as_node='keigo_copywriter' → next=critic_gate (giữ nội dung mail đã soạn).
            await self.graph.aupdate_state(_config(workflow_id), patch, as_node="keigo_copywriter")

        reopen_count = outreach["reopen_count"]
        if background:
            _spawn(self._reopen_invoke(workflow_id, prev_count, reopen_count))
            return {"workflow_id": workflow_id, "status": "accepted", "next_node": None, "pipeline_status": None}

        return await self._reopen_invoke(workflow_id, prev_count, reopen_count)

    async def _reopen_invoke(self, workflow_id: str, prev_count: int, reopen_count: int) -> dict:
        """Chạy critic_gate → dừng trước hitl_mail_gate + đồng bộ + phát SSE. Sync hoặc nền."""
        try:
            async with _wf_lock(workflow_id):
                await self.graph.ainvoke(None, _config(workflow_id))
                result = await self._sync_and_publish(workflow_id, prev_event_count=prev_count)
            await broker.publish(
                make_event("mail.reopened", workflow_id, node="hitl_mail_gate", reopen_count=reopen_count)
            )
            return {
                "workflow_id": workflow_id,
                "status": "reopened",
                "next_node": result["next"][0] if result["next"] else result["node"],
                "pipeline_status": result["status"],
            }
        except Exception as exc:  # noqa: BLE001
            logger.exception("reopen_mail background failed: %s", workflow_id)
            await broker.publish(make_event("workflow.error", workflow_id, node="hitl_mail_gate", error=str(exc)[:300]))
            return {"workflow_id": workflow_id, "status": "error", "error": str(exc)}

    async def resume_with_patch(
        self, workflow_id: str, patch: dict, *, approval_type: str, background: bool = False,
        processing: str | None = None,
    ) -> dict:
        """Áp quyết định HITL rồi resume graph.

        `background=True` (mặc định cho API duyệt): ghi quyết định (aupdate_state, nhanh)
        xong TRẢ VỀ NGAY 'accepted'; phần chạy graph nặng (LLM re-gen / gửi SMTP) chạy nền
        và phát SSE (hitl.resolved / workflow.*) để FE cập nhật. FE không phải chờ quay.

        `processing` ('rewriting' | 'sending'): đặt cờ việc nền TRƯỚC khi spawn task →
        màn hình duyệt hiện đúng "AI đang viết lại…" / "Đang gửi…" thay vì vẫn là
        "chờ duyệt" (pipeline_status chưa đổi cho tới khi graph chạy xong).
        """
        async with _wf_lock(workflow_id):  # ghi quyết định độc quyền (không đè lên graph đang chạy)
            snap = await self._snapshot(workflow_id)
            if not snap.next:
                return {"workflow_id": workflow_id, "status": "not_interrupted", "next": ()}
            prev_count = len(snap.values.get("events", []))
            await self.graph.aupdate_state(_config(workflow_id), patch)

        if background:
            if processing:
                await _set_processing(workflow_id, processing)
            await broker.publish(
                make_event(
                    "hitl.accepted", workflow_id, node="hitl_mail_gate",
                    approval_type=approval_type, processing=processing,
                )
            )
            _spawn(self._resume_invoke(workflow_id, prev_count, approval_type, processing=processing))
            return {
                "workflow_id": workflow_id, "status": "accepted", "next_node": None,
                "pipeline_status": None, "processing_status": processing,
            }

        return await self._resume_invoke(workflow_id, prev_count, approval_type, processing=processing)

    async def _resume_invoke(
        self, workflow_id: str, prev_count: int, approval_type: str, *, processing: str | None = None
    ) -> dict:
        """Chạy graph tới interrupt/kết thúc + đồng bộ + phát SSE. Dùng cả sync lẫn nền."""
        try:
            async with _wf_lock(workflow_id):  # tuần tự với reopen trên cùng thread
                await self.graph.ainvoke(None, _config(workflow_id))
                result = await self._sync_and_publish(workflow_id, prev_event_count=prev_count)
            # Việc nền xong → xóa cờ (sau _sync_and_publish để pipeline_status đã là giá trị mới).
            if processing:
                await _set_processing(workflow_id, None)
            next_node = result["next"][0] if result["next"] else result["node"]
            await broker.publish(
                make_event("hitl.resolved", workflow_id, node="hitl_mail_gate", approval_type=approval_type)
            )
            return {
                "workflow_id": workflow_id,
                "status": "resumed",
                "next_node": next_node,
                "pipeline_status": result["status"],
            }
        except Exception as exc:  # noqa: BLE001 — chạy nền: lỗi báo qua SSE, không raise lên request
            logger.exception("resume_with_patch background failed: %s", workflow_id)
            # Giữ cờ 'failed' + thông điệp → màn duyệt hiện lỗi thay vì im lặng quay lại "chờ duyệt".
            if processing:
                await _set_processing(workflow_id, "failed", error=str(exc)[:500])
            await broker.publish(
                make_event("workflow.error", workflow_id, node="hitl_mail_gate", error=str(exc)[:300])
            )
            return {"workflow_id": workflow_id, "status": "error", "error": str(exc)}

    async def close_workflow(self, workflow_id: str) -> dict:
        """Đóng thủ công 1 workflow — set pipeline_status='closed' (KHÔNG archive).

        Vẫn hiển thị ở danh sách 'all'; bộ lọc 'Open' sẽ ẩn. Không đụng graph
        state (workflow đã đóng sẽ không resume nữa)."""
        async with engine.begin() as conn:
            row = (
                await conn.execute(
                    text(
                        """
                        UPDATE workflows
                        SET pipeline_status = CAST('closed' AS pipeline_status),
                            current_node = CAST('archive' AS agent_node),
                            is_interrupted = FALSE,
                            pending_approval_type = NULL
                        WHERE workflow_id = CAST(:wid AS uuid) AND archived_at IS NULL
                        RETURNING company_name
                        """
                    ),
                    {"wid": workflow_id},
                )
            ).first()
        if not row:
            return {"workflow_id": workflow_id, "status": "not_found"}
        await broker.publish(
            make_event("workflow.completed", workflow_id, node="archive", pipeline_status="closed")
        )
        return {"workflow_id": workflow_id, "status": "closed", "company_name": row[0]}

    async def handle_inbound_reply(self, workflow_id: str, reply_text: str = "") -> dict:
        """Reply về → ghi vào conversation.thread + resume `wait_response` (P2).

        P1 (graph đã END sau outbound) → chỉ ghi nhận (con người xử lý).
        """
        snap = await self._snapshot(workflow_id)
        if not snap.values:
            return {"workflow_id": workflow_id, "status": "not_found"}
        if not snap.next:
            return {"workflow_id": workflow_id, "status": "ended_p1_manual"}
        prev = len(snap.values.get("events", []))
        execution = {**snap.values.get("execution", {}), "customer_response": "interested"}
        patch = {"execution": execution}
        if reply_text:
            conv = dict(snap.values.get("conversation", {}))
            conv["thread"] = list(conv.get("thread", [])) + [
                {"role": "customer", "text": reply_text, "at": now_iso()}
            ]
            patch["conversation"] = conv
        await self.graph.aupdate_state(_config(workflow_id), patch)
        await self.graph.ainvoke(None, _config(workflow_id))
        await self._sync_and_publish(workflow_id, prev)
        return {"workflow_id": workflow_id, "status": "resumed"}

    async def dispatch_followups(self, limit: int, *, background: bool = False) -> dict:
        """Cron follow-up: resume workflow `wait_response` tới hạn next_followup_at.

        FIFO theo next_followup_at, trần `limit` (SEND_BATCH_LIMIT) mỗi lần chạy.
        `background=True` (từ Console): trả ngay {due_found} + xử lý nền (mỗi workflow
        chạy graph nặng) → UI không phải chờ quay.
        """
        wids = await self._due_followups(limit)
        if background:
            _spawn(self._dispatch_process(wids))
            return {"dispatched": 0, "due_found": len(wids), "limit": limit, "background": True}
        dispatched = await self._dispatch_process(wids)
        return {"dispatched": dispatched, "due_found": len(wids), "limit": limit}

    async def _due_followups(self, limit: int) -> list[str]:
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        """
                        SELECT workflow_id FROM workflows
                        WHERE is_interrupted = TRUE AND current_node = 'wait_response'
                          AND (state_snapshot->'engagement'->>'next_followup_at') IS NOT NULL
                          AND (state_snapshot->'engagement'->>'next_followup_at')::timestamptz <= now()
                          AND COALESCE(state_snapshot->'execution'->>'customer_response','no_reply') = 'no_reply'
                        ORDER BY (state_snapshot->'engagement'->>'next_followup_at')::timestamptz ASC
                        LIMIT :limit
                        """
                    ),
                    {"limit": limit},
                )
            ).all()
        return [str(r[0]) for r in rows]

    async def _dispatch_process(self, wids: list[str]) -> int:
        dispatched = 0
        for wid in wids:
            try:
                async with _wf_lock(wid):
                    snap = await self._snapshot(wid)
                    if not snap.next:
                        continue
                    prev = len(snap.values.get("events", []))
                    await self.graph.ainvoke(None, _config(wid))
                    await self._sync_and_publish(wid, prev)
                dispatched += 1
            except Exception:  # noqa: BLE001 — 1 workflow lỗi không chặn cả lô
                logger.exception("dispatch followup failed: %s", wid)
        return dispatched

    async def get_state(self, workflow_id: str) -> dict | None:
        snap = await self._snapshot(workflow_id)
        if not snap.values:
            return None
        values = dict(snap.values)
        nxt = tuple(snap.next or ())
        if nxt:
            # Overlay trạng thái khi đang interrupt (node gate chưa chạy)
            derived = _derive(values, nxt)
            values["pipeline_status"] = derived["status"]
            values["current_node"] = derived["node"]
        return values

    async def graph_history(self, workflow_id: str) -> dict | None:
        snap = await self._snapshot(workflow_id)
        if not snap.values:
            return None
        values = snap.values
        nxt = tuple(snap.next or ())

        seen: dict[str, dict] = {}
        order: list[str] = []
        for ev in values.get("events", []):
            node = ev.get("node")
            if not node:
                continue
            if ev.get("type") in ("agent.completed", "workflow.completed"):
                if node not in seen:
                    order.append(node)
                seen[node] = {
                    "node": node,
                    "status": "completed",
                    "completed_at": ev.get("at"),
                    "started_at": seen.get(node, {}).get("started_at"),
                }

        nodes = [seen[n] for n in order]
        if nxt:
            paused = nxt[0]
            nodes.append({"node": paused, "status": "paused", "started_at": None, "completed_at": None})

        return {
            "workflow_id": workflow_id,
            "graph_version": values.get("graph_version", runtime.graph_version),
            "nodes": nodes,
            "current_node": (nxt[0] if nxt else values.get("current_node")),
            "is_interrupted": bool(nxt),
        }


service = WorkflowService()
