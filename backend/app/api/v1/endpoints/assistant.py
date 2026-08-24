"""Agent Console API — orchestrator chat (P1).

Người dùng ra lệnh bằng ngôn ngữ tự nhiên → LLM (Sonnet) quyết định 1 trong các
tool cố định. Tool READ chạy ngay; tool MUTATING trả `proposed_action` (KHÔNG chạy)
để UI xác nhận, sau đó client gọi `/assistant/confirm` mới thực thi (HITL gate).

Tool cố định (không cho LLM gọi tự do ngoài danh sách):
- query_workflows  (read)    — liệt kê/đếm công ty theo filter
- create_workflow  (mutating)— tạo lead thủ công + chạy pipeline
- run_senses_scan  (mutating)— Senses houjin scan
- import_excel     (mutating)— import lead từ Excel
- dispatch_followups (mutating) — gửi follow-up tới hạn
"""

from __future__ import annotations

import json
import logging
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from app.core.config import settings
from app.core.database import engine
from app.services.senses_service import senses_service
from app.services.workflow_service import service

logger = logging.getLogger("ai_revenue.assistant")

router = APIRouter(prefix="/assistant", tags=["assistant"])

READ_TOOLS = {"query_workflows"}
MUTATING_TOOLS = {"create_workflow", "run_senses_scan", "import_excel", "dispatch_followups"}

_DECISION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "tool": {
            "type": "string",
            "enum": ["none", "query_workflows", "create_workflow", "run_senses_scan",
                     "import_excel", "dispatch_followups"],
        },
        "args_json": {"type": "string"},
        "summary": {"type": "string"},
    },
    "required": ["reply", "tool", "args_json", "summary"],
    "additionalProperties": False,
}

# Ngôn ngữ đầu ra của LLM (reply/summary) theo locale UI. Chỉ đổi NGÔN NGỮ TRẢ LỜI;
# phần mô tả tool giữ nguyên để không phá tính ổn định của prompt.
_REPLY_LANG = {
    "vi": "tiếng Việt",
    "ja": "tiếng Nhật (日本語)",
}
_DEFAULT_LANG = _REPLY_LANG["vi"]


def _build_system(locale: str) -> str:
    lang = _REPLY_LANG.get(locale, _DEFAULT_LANG)
    return f"""Bạn là Agent Console của AI Revenue Squad (Sample Co) — trợ lý vận hành cho pipeline outbound B2B.
Người dùng có thể nhập lệnh/câu hỏi bằng tiếng Việt hoặc tiếng Nhật. Hãy chọn ĐÚNG MỘT tool trong danh sách, hoặc tool="none" nếu chỉ cần trả lời/hỏi thêm.

Tool và args_json (chuỗi JSON):
- query_workflows (đọc): xem danh sách công ty. args: {{"lead_temperature"?: "cold|warm|hot", "status"?: "...", "pending_approval"?: true, "limit"?: 10}}
- create_workflow (ghi): tạo lead mới + chạy pipeline. args: {{"company_name": "...", "pain_points"?: ["..."], "contact_email"?: "...", "lead_temperature"?: "warm", "industry"?: "..."}}
- run_senses_scan (ghi): quét công ty → tạo company + điều tra web (KHÔNG tạo workflow). args: {{"pref_names"?: ["愛知県"], "kind"?: "株式会社", "city_name"?: "", "max_pages"?: 2, "limit"?: 10}} — limit = số công ty muốn quét lần này (1-200)
- import_excel (ghi): import lead từ Excel. args: {{"file_path"?: "..."}} (bỏ trống dùng đường dẫn mặc định)
- dispatch_followups (ghi): gửi follow-up tới hạn. args: {{"limit"?: 50}}

Quy tắc:
- args_json LUÔN là chuỗi JSON hợp lệ (vd "{{}}" nếu không có tham số).
- reply: câu trả lời ngắn gọn, lịch sự, VIẾT BẰNG {lang}. Với tool ghi, nói rõ bạn sẽ làm gì và rằng cần người dùng xác nhận.
- summary: tóm tắt 1 dòng hành động, VIẾT BẰNG {lang}, để hiển thị trên thẻ xác nhận.
- KHÔNG bịa workflow_id. Nếu thiếu thông tin bắt buộc (vd tên công ty), đặt tool="none" và hỏi lại.
"""


class ChatTurn(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    message: str
    history: list[ChatTurn] = []
    scope_workflow_id: str | None = None
    locale: str = "vi"


class ProposedAction(BaseModel):
    tool: str
    args: dict[str, Any] = {}
    summary: str = ""


class ConfirmRequest(BaseModel):
    tool: str
    args: dict[str, Any] = {}


async def _query_workflows(args: dict[str, Any]) -> dict[str, Any]:
    where = ["archived_at IS NULL"]
    params: dict[str, Any] = {}
    if args.get("lead_temperature"):
        where.append("lead_temperature = CAST(:temp AS lead_temperature)")
        params["temp"] = args["lead_temperature"]
    if args.get("status"):
        where.append("pipeline_status = CAST(:st AS pipeline_status)")
        params["st"] = args["status"]
    if args.get("pending_approval"):
        where.append("pending_approval_type IS NOT NULL")
    limit = min(int(args.get("limit", 10) or 10), 50)
    clause = " AND ".join(where)
    async with engine.connect() as conn:
        total = (await conn.execute(text(f"SELECT count(*) FROM workflows WHERE {clause}"), params)).scalar_one()
        rows = (
            await conn.execute(
                text(
                    f"""SELECT workflow_id, company_name, pipeline_status, current_node,
                               lead_temperature, fit_score,
                               state_snapshot->>'name_dedupe_date' AS name_dedupe_date
                        FROM workflows WHERE {clause}
                        ORDER BY updated_at DESC LIMIT :limit"""
                ),
                {**params, "limit": limit},
            )
        ).mappings().all()
    return {
        "kind": "workflows",
        "total": total,
        "data": [
            {
                "workflow_id": str(r["workflow_id"]),
                "company_name": r["company_name"],
                "pipeline_status": r["pipeline_status"],
                "current_node": r["current_node"],
                "lead_temperature": r["lead_temperature"],
                "fit_score": r["fit_score"],
                "name_dedupe_date": r["name_dedupe_date"],
            }
            for r in rows
        ],
    }


async def _execute_mutating(tool: str, args: dict[str, Any]) -> dict[str, Any]:
    if tool == "create_workflow":
        company = (args.get("company_name") or "").strip()
        if not company:
            raise HTTPException(422, detail={"error": {"code": "INVALID_DECISION", "message": "Thiếu company_name"}})
        email = args.get("contact_email")
        discovery = {
            "source_platform": "manual",
            "raw_lead_id": f"CONSOLE-{uuid4().hex[:8]}",
            "company_name": company,
            "contact_email": email,
            "contact_channel": "email" if email else None,
            "pain_points_raw": args.get("pain_points") or [],
            "lead_temperature": args.get("lead_temperature") or "warm",
            "industry": args.get("industry"),
        }
        result = await service.create_from_seed(
            mode="from_listing", discovery=discovery, profile_seed=None, background=True
        )
        return {
            "kind": "workflow_created",
            "workflow_id": result["workflow_id"],
            "company_name": company,
            "name_dedupe_date": result.get("name_dedupe_date"),
            "pipeline_status": result["status"],
            "current_node": result["node"],
            "fit_score": result.get("fit"),
        }

    if tool == "run_senses_scan":
        prefs = args.get("pref_names") or [p.strip() for p in settings.houjin_pref_priority.split(",") if p.strip()]
        # "quét 10 công ty" → limit; kẹp 1..200 như API để LLM không đặt số vô lý.
        raw_limit = args.get("limit")
        limit = max(1, min(200, int(raw_limit))) if str(raw_limit or "").strip().isdigit() else None
        try:
            job_id = await senses_service.start_houjin_scan(
                kind=args.get("kind") or "株式会社",
                pref_names=prefs,
                city_name=args.get("city_name"),
                max_pages=int(args.get("max_pages", 2) or 2),
                limit=limit,
            )
        except RuntimeError as exc:
            raise HTTPException(503, detail={"error": {"code": "BUDGET_BREAKER", "message": str(exc)}}) from exc
        return {"kind": "job", "job_type": "senses_scan", "job_id": job_id, "pref_names": prefs}

    if tool == "import_excel":
        path = args.get("file_path") or settings.resolved_excel_leads_path
        job_id = await senses_service.start_excel_import(file_path=path, s3_uri=None, sheet=None, mapping=None)
        return {"kind": "job", "job_type": "excel_import", "job_id": job_id, "file_path": path}

    if tool == "dispatch_followups":
        result = await service.dispatch_followups(limit=int(args.get("limit", 50) or 50), background=True)
        return {"kind": "followups", **result}

    raise HTTPException(422, detail={"error": {"code": "UNKNOWN_TOOL", "message": tool}})


_FALLBACK_REPLY = {
    "vi": ("Hiện chưa kết nối được LLM nên mình chưa tự suy luận lệnh. "
           "Bạn có thể dùng các nút thao tác nhanh (Tạo lead / Chạy scan / Import Excel / Dispatch follow-up)."),
    "ja": ("現在LLMに接続できないため、コマンドを自動で解釈できません。"
           "クイック操作ボタン（リード作成 / スキャン実行 / Excelインポート / フォローアップ送信）をご利用ください。"),
}


def _fallback_reply(locale: str) -> str:
    return _FALLBACK_REPLY.get(locale, _FALLBACK_REPLY["vi"])


@router.post("/chat")
async def chat(body: ChatRequest):
    """Orchestrator 1 lượt: LLM chọn tool. READ chạy ngay; MUTATING trả proposed_action."""
    history = "\n".join(f"{t.role}: {t.content}" for t in body.history[-6:])
    parts: list[str] = []
    if history:
        parts.append("Lịch sử:\n" + history)
    parts.append(f"Người dùng: {body.message}")
    if body.scope_workflow_id:
        parts.append(f"Ngữ cảnh: đang gắn với workflow_id={body.scope_workflow_id}.")
    user_content = "\n\n".join(parts)

    try:
        from app.llm import client as llm

        res = await llm.invoke(
            agent="assistant",
            system=_build_system(body.locale),
            user_content=user_content,
            output_schema=_DECISION_SCHEMA,
        )
        decision = json.loads(res.text)
    except Exception as exc:  # noqa: BLE001
        logger.warning("assistant LLM failed: %s", exc)
        return {"reply": _fallback_reply(body.locale), "proposed_action": None, "tool_result": None}

    tool = decision.get("tool", "none")
    reply = decision.get("reply") or ""
    try:
        args = json.loads(decision.get("args_json") or "{}")
        if not isinstance(args, dict):
            args = {}
    except json.JSONDecodeError:
        args = {}

    if tool in READ_TOOLS:
        result = await _query_workflows(args)
        return {"reply": reply, "proposed_action": None, "tool_result": result}

    if tool in MUTATING_TOOLS:
        return {
            "reply": reply,
            "proposed_action": {"tool": tool, "args": args, "summary": decision.get("summary") or ""},
            "tool_result": None,
        }

    return {"reply": reply, "proposed_action": None, "tool_result": None}


@router.post("/confirm")
async def confirm(body: ConfirmRequest):
    """Thực thi 1 hành động MUTATING sau khi người dùng xác nhận (HITL gate)."""
    if body.tool not in MUTATING_TOOLS:
        raise HTTPException(422, detail={"error": {"code": "UNKNOWN_TOOL", "message": body.tool}})
    result = await _execute_mutating(body.tool, body.args)
    return {"status": "executed", "tool": body.tool, "tool_result": result}
