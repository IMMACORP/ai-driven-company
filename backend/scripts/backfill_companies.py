"""Backfill bảng `companies` từ `workflows` hiện có (chạy 1 lần sau migration 019).

Gom workflow theo identity_key (tên+địa chỉ) → tạo/merge company, gán
`workflows.company_id`, seed override/fit/temp/activities. Tái dùng CHÍNH logic
runtime (resolve_and_merge_company + sync_company_from_workflow) để nhất quán.

Xử lý theo thứ tự updated_at TĂNG DẦN → workflow cập nhật gần nhất ghi đè sau cùng
(latest-wins), khớp hành vi đồng bộ lúc chạy graph.

Usage:
    cd backend && uv run python scripts/backfill_companies.py
"""

from __future__ import annotations

import asyncio
import pathlib
import sys

# Cho phép `python scripts/backfill_companies.py` từ thư mục backend (thêm backend/ vào path).
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from sqlalchemy import text

from app.core.database import engine
from app.services.company_service import resolve_and_merge_company, sync_company_from_workflow


async def main() -> int:
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    """
                    SELECT workflow_id, company_name, state_snapshot
                    FROM workflows
                    ORDER BY updated_at ASC
                    """
                )
            )
        ).mappings().all()

    processed = 0
    for r in rows:
        wid = str(r["workflow_id"])
        values = dict(r["state_snapshot"] or {})
        values.setdefault("workflow_id", wid)
        discovery = dict(values.get("discovery") or {})
        # Stub cũ có thể thiếu discovery.company_name → lấy từ cột workflows.
        discovery.setdefault("company_name", r["company_name"])
        values["discovery"] = discovery

        company_id = await resolve_and_merge_company(discovery)
        async with engine.begin() as conn:
            await conn.execute(
                text("UPDATE workflows SET company_id = CAST(:cid AS uuid) WHERE workflow_id = CAST(:wid AS uuid)"),
                {"cid": company_id, "wid": wid},
            )
        await sync_company_from_workflow(company_id, values)
        processed += 1

    async with engine.connect() as conn:
        companies = (await conn.execute(text("SELECT count(*) FROM companies"))).scalar_one()
        unlinked = (
            await conn.execute(text("SELECT count(*) FROM workflows WHERE company_id IS NULL"))
        ).scalar_one()
    await engine.dispose()
    print(f"Backfill done: {processed} workflows -> {companies} companies. Workflows without company_id: {unlinked}.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
