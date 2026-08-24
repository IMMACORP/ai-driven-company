"""Knowledge Base API — case studies CRUD + prompts + prompt-regression eval ([06], [08])."""

from __future__ import annotations

import json
import re
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from app.core.database import engine
from app.llm import criteria_repo, prompt_repo
from app.schemas.knowledge import (
    CaseStudyCreate,
    CaseStudyResponse,
    CaseStudyUpdate,
    ScanCriteriaCreate,
    ScanCriteriaUpdate,
)

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

_TOLERANCE = 10
_CS_ID = re.compile(r"^CS-\d{3}$")

_CS_COLUMNS = """
    id, title_ja, title_vi, hook_message, pain_signals,
    solution_summary, roi_metrics, poc_hook, keigo_hook, is_active,
    created_at, updated_at
"""


def _score(content: str) -> float:
    c = (content or "").strip()
    if not c:
        return 0.0
    s = 50.0
    if len(c) >= 50:
        s += 30
    if any(k in c for k in ("JSON", "出力", "敬語", "fit_score", "Case", "case", "PoC")):
        s += 20
    return min(100.0, s)


def _row_to_dict(row) -> dict[str, Any]:
    d = dict(row)
    for k in ("created_at", "updated_at"):
        if d.get(k) is not None:
            d[k] = d[k].isoformat()
    return d


def _full_chunk_content(cs: dict[str, Any]) -> str:
    return (
        f"{cs['id']} {cs['title_ja']}: {cs['hook_message']} "
        f"{cs['solution_summary']} PoC: {cs['poc_hook']}"
    )


async def _sync_full_chunk(conn, cs: dict[str, Any]) -> None:
    """Đồng bộ chunk RAG `full` sau create/update (reset embedding để re-embed)."""
    await conn.execute(
        text(
            """
            INSERT INTO case_study_chunks (case_study_id, chunk_key, chunk_type, content)
            VALUES (:id, 'full', 'full', :content)
            ON CONFLICT (case_study_id, chunk_key) DO UPDATE SET
                content = EXCLUDED.content,
                embedded_at = NULL,
                embedding = NULL
            """
        ),
        {"id": cs["id"], "content": _full_chunk_content(cs)},
    )


async def _fetch_one(conn, cs_id: str) -> dict[str, Any] | None:
    row = (
        await conn.execute(
            text(f"SELECT {_CS_COLUMNS} FROM case_studies WHERE id = :id"),
            {"id": cs_id},
        )
    ).mappings().first()
    return _row_to_dict(row) if row else None


def _validate_id(cs_id: str) -> str:
    cs_id = cs_id.strip().upper()
    if not _CS_ID.match(cs_id):
        raise HTTPException(
            status_code=422,
            detail={"error": {"code": "INVALID_CASE_STUDY_ID", "message": "id phải có dạng CS-XXX"}},
        )
    return cs_id


@router.get("/case-studies")
async def list_case_studies(active_only: bool = False):
    clause = "WHERE is_active = TRUE" if active_only else ""
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text(f"SELECT {_CS_COLUMNS} FROM case_studies {clause} ORDER BY id")
            )
        ).mappings().all()
    return {"data": [_row_to_dict(r) for r in rows]}


@router.get("/case-studies/{cs_id}")
async def get_case_study(cs_id: str):
    cs_id = _validate_id(cs_id)
    async with engine.connect() as conn:
        row = await _fetch_one(conn, cs_id)
    if not row:
        raise HTTPException(status_code=404, detail={"error": {"code": "CASE_STUDY_NOT_FOUND", "message": cs_id}})
    return {"data": row}


@router.post("/case-studies", status_code=201)
async def create_case_study(body: CaseStudyCreate):
    payload = body.model_dump()
    cs_id = payload["id"]
    async with engine.begin() as conn:
        exists = (
            await conn.execute(text("SELECT 1 FROM case_studies WHERE id = :id"), {"id": cs_id})
        ).first()
        if exists:
            raise HTTPException(
                status_code=409,
                detail={"error": {"code": "CASE_STUDY_EXISTS", "message": f"{cs_id} đã tồn tại"}},
            )
        await conn.execute(
            text(
                """
                INSERT INTO case_studies (
                    id, title_ja, title_vi, hook_message, pain_signals,
                    solution_summary, roi_metrics, poc_hook, keigo_hook, is_active
                ) VALUES (
                    :id, :title_ja, :title_vi, :hook_message, :pain_signals,
                    :solution_summary, CAST(:roi AS jsonb), :poc_hook, :keigo_hook, :is_active
                )
                """
            ),
            {
                **payload,
                "roi": json.dumps(payload["roi_metrics"], ensure_ascii=False),
            },
        )
        row = await _fetch_one(conn, cs_id)
        assert row
        await _sync_full_chunk(conn, row)
    return {"data": row}


@router.put("/case-studies/{cs_id}")
async def update_case_study(cs_id: str, body: CaseStudyUpdate):
    cs_id = _validate_id(cs_id)
    payload = body.model_dump()
    async with engine.begin() as conn:
        exists = (
            await conn.execute(text("SELECT 1 FROM case_studies WHERE id = :id"), {"id": cs_id})
        ).first()
        if not exists:
            raise HTTPException(status_code=404, detail={"error": {"code": "CASE_STUDY_NOT_FOUND", "message": cs_id}})
        await conn.execute(
            text(
                """
                UPDATE case_studies SET
                    title_ja = :title_ja,
                    title_vi = :title_vi,
                    hook_message = :hook_message,
                    pain_signals = :pain_signals,
                    solution_summary = :solution_summary,
                    roi_metrics = CAST(:roi AS jsonb),
                    poc_hook = :poc_hook,
                    keigo_hook = :keigo_hook,
                    is_active = :is_active
                WHERE id = :id
                """
            ),
            {
                "id": cs_id,
                **payload,
                "roi": json.dumps(payload["roi_metrics"], ensure_ascii=False),
            },
        )
        row = await _fetch_one(conn, cs_id)
        assert row
        await _sync_full_chunk(conn, row)
    return {"data": row}


@router.delete("/case-studies/{cs_id}")
async def delete_case_study(cs_id: str):
    cs_id = _validate_id(cs_id)
    async with engine.begin() as conn:
        res = await conn.execute(
            text("DELETE FROM case_studies WHERE id = :id RETURNING id"),
            {"id": cs_id},
        )
        deleted = res.first()
    if not deleted:
        raise HTTPException(status_code=404, detail={"error": {"code": "CASE_STUDY_NOT_FOUND", "message": cs_id}})
    return {"status": "deleted", "id": cs_id}


@router.get("/prompts")
async def list_prompts():
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    """
                    SELECT p.prompt_key, p.description, p.agent_name,
                           v.version_label, v.content, v.max_tokens
                    FROM prompts p
                    LEFT JOIN prompt_versions v ON v.prompt_key = p.prompt_key AND v.is_current
                    ORDER BY p.prompt_key
                    """
                )
            )
        ).mappings().all()
    return {"data": [dict(r) for r in rows]}


class PromptUpdate(BaseModel):
    content: str
    version: str | None = None  # bỏ qua — version tự tăng 1 ở server (v1→v2→v3…)


async def _next_version_label(conn, table: str, key_col: str, key: str) -> str:
    """Version kế tiếp = (số version hiện có)+1 → v1, v2, v3… (bỏ qua nhãn đã tồn tại
    để không đụng dữ liệu cũ dạng timestamp)."""
    rows = (
        await conn.execute(text(f"SELECT version_label FROM {table} WHERE {key_col} = :k"), {"k": key})
    ).all()
    labels = {r[0] for r in rows}
    n = len(labels) + 1
    while f"v{n}" in labels:
        n += 1
    return f"v{n}"


@router.put("/prompts/{prompt_key}")
async def update_prompt(prompt_key: str, body: PromptUpdate):
    async with engine.begin() as conn:
        cur = (
            await conn.execute(
                text("SELECT content FROM prompt_versions WHERE prompt_key = :k AND is_current LIMIT 1"),
                {"k": prompt_key},
            )
        ).first()
        baseline = _score(cur[0]) if cur else 0.0
        new = _score(body.content)
        passed = new >= baseline - _TOLERANCE
        version = await _next_version_label(conn, "prompt_versions", "prompt_key", prompt_key)

        await conn.execute(
            text(
                """
                INSERT INTO prompt_eval_runs (prompt_key, version_label, score, baseline_score, passed, details)
                VALUES (:k, :v, :s, :b, :p, CAST(:d AS jsonb))
                """
            ),
            {
                "k": prompt_key,
                "v": version,
                "s": new,
                "b": baseline,
                "p": passed,
                "d": '{"gate":"deterministic_golden_v1"}',
            },
        )
        if not passed:
            raise HTTPException(
                status_code=422,
                detail={
                    "error": {
                        "code": "PROMPT_EVAL_REGRESSION",
                        "message": f"Điểm mới {new} < baseline {baseline} - {_TOLERANCE} → chặn promote",
                    }
                },
            )
        await conn.execute(
            text("UPDATE prompt_versions SET is_current = FALSE WHERE prompt_key = :k"),
            {"k": prompt_key},
        )
        await conn.execute(
            text(
                """
                INSERT INTO prompt_versions (prompt_key, version_label, content, is_current)
                VALUES (:k, :v, :c, TRUE)
                ON CONFLICT (prompt_key, version_label)
                DO UPDATE SET content = EXCLUDED.content, is_current = TRUE
                """
            ),
            {"k": prompt_key, "v": version, "c": body.content},
        )
    prompt_repo.invalidate(prompt_key)
    return {"status": "promoted", "prompt_key": prompt_key, "version": version, "score": new, "baseline": baseline}


# ── Scan Criteria (bộ tiêu chí quét lead — [12-criteria-scan]) ──


@router.get("/scan-criteria")
async def list_scan_criteria():
    """List profile tiêu chí + config version is_current (như Prompt Master)."""
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    """
                    SELECT c.criteria_key, c.name, c.description, c.is_active,
                           v.version_label, v.config, v.created_at
                    FROM scan_criteria c
                    LEFT JOIN scan_criteria_versions v
                        ON v.criteria_key = c.criteria_key AND v.is_current
                    ORDER BY c.criteria_key
                    """
                )
            )
        ).mappings().all()
    out = []
    for r in rows:
        d = dict(r)
        if d.get("created_at") is not None:
            d["created_at"] = d["created_at"].isoformat()
        out.append(d)
    return {"data": out}


@router.get("/scan-criteria/{criteria_key}")
async def get_scan_criteria(criteria_key: str):
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    """
                    SELECT c.criteria_key, c.name, c.description, c.is_active,
                           v.version_label, v.config
                    FROM scan_criteria c
                    LEFT JOIN scan_criteria_versions v
                        ON v.criteria_key = c.criteria_key AND v.is_current
                    WHERE c.criteria_key = :k
                    """
                ),
                {"k": criteria_key},
            )
        ).mappings().first()
    if not row:
        raise HTTPException(404, detail={"error": {"code": "SCAN_CRITERIA_NOT_FOUND", "message": criteria_key}})
    return {"data": dict(row)}


@router.post("/scan-criteria", status_code=201)
async def create_scan_criteria(body: ScanCriteriaCreate):
    config_json = json.dumps(body.config.model_dump(), ensure_ascii=False)
    async with engine.begin() as conn:
        exists = (
            await conn.execute(
                text("SELECT 1 FROM scan_criteria WHERE criteria_key = :k"), {"k": body.criteria_key}
            )
        ).first()
        if exists:
            raise HTTPException(
                409, detail={"error": {"code": "SCAN_CRITERIA_EXISTS", "message": f"{body.criteria_key} đã tồn tại"}}
            )
        await conn.execute(
            text(
                "INSERT INTO scan_criteria (criteria_key, name, description) VALUES (:k, :n, :d)"
            ),
            {"k": body.criteria_key, "n": body.name, "d": body.description},
        )
        await conn.execute(
            text(
                """
                INSERT INTO scan_criteria_versions (criteria_key, version_label, config, is_current, created_by)
                VALUES (:k, 'v1', CAST(:c AS jsonb), TRUE, 'api')
                """
            ),
            {"k": body.criteria_key, "c": config_json},
        )
    criteria_repo.invalidate(body.criteria_key)
    return {"status": "created", "criteria_key": body.criteria_key, "version": "v1"}


@router.put("/scan-criteria/{criteria_key}")
async def update_scan_criteria(criteria_key: str, body: ScanCriteriaUpdate):
    """Promote 1 version config mới (như update_prompt): flip is_current + invalidate cache."""
    config_json = json.dumps(body.config.model_dump(), ensure_ascii=False)
    async with engine.begin() as conn:
        exists = (
            await conn.execute(
                text("SELECT 1 FROM scan_criteria WHERE criteria_key = :k"), {"k": criteria_key}
            )
        ).first()
        if not exists:
            raise HTTPException(404, detail={"error": {"code": "SCAN_CRITERIA_NOT_FOUND", "message": criteria_key}})
        version = await _next_version_label(conn, "scan_criteria_versions", "criteria_key", criteria_key)
        if body.name is not None or body.description is not None:
            await conn.execute(
                text(
                    """
                    UPDATE scan_criteria SET
                        name = COALESCE(:n, name),
                        description = COALESCE(:d, description)
                    WHERE criteria_key = :k
                    """
                ),
                {"k": criteria_key, "n": body.name, "d": body.description},
            )
        await conn.execute(
            text("UPDATE scan_criteria_versions SET is_current = FALSE WHERE criteria_key = :k"),
            {"k": criteria_key},
        )
        await conn.execute(
            text(
                """
                INSERT INTO scan_criteria_versions (criteria_key, version_label, config, is_current, created_by)
                VALUES (:k, :v, CAST(:c AS jsonb), TRUE, 'api')
                ON CONFLICT (criteria_key, version_label)
                DO UPDATE SET config = EXCLUDED.config, is_current = TRUE
                """
            ),
            {"k": criteria_key, "v": version, "c": config_json},
        )
    criteria_repo.invalidate(criteria_key)
    return {"status": "promoted", "criteria_key": criteria_key, "version": version}
