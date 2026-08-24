"""`check_suppression` + quản lý suppression_list ([09-security-compliance §3]).

Check ở ingest + compliance_guard (trước send). Khóa: 法人番号 hoặc tên chuẩn hóa.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from app.core.database import engine
from app.tools.internal.normalize import normalize_company_name


def normalize_email(email: str | None) -> str | None:
    """Chuẩn hóa email cho blacklist (trim + lowercase). Rỗng → None."""
    e = (email or "").strip().lower()
    return e or None


async def check_suppression(
    corporate_number: str | None, company_name: str | None = None, email: str | None = None
) -> dict[str, Any]:
    norm = normalize_company_name(company_name or "")
    email_n = normalize_email(email) or ""
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    """
                    SELECT reason FROM suppression_list
                    WHERE (corporate_number = :corp AND :corp <> '')
                       OR (company_name_normalized = :norm AND :norm <> '')
                       OR (email_normalized = :email AND :email <> '')
                    ORDER BY added_at DESC LIMIT 1
                    """
                ),
                {"corp": corporate_number or "", "norm": norm, "email": email_n},
            )
        ).first()
    return {"suppressed": bool(row), "reason": (row[0] if row else None)}


async def add_suppression(
    *,
    corporate_number: str | None,
    company_name: str | None,
    reason: str,
    source: str = "manual",
    email: str | None = None,
) -> None:
    norm = normalize_company_name(company_name or "") or None
    email_n = normalize_email(email)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                """
                INSERT INTO suppression_list (corporate_number, company_name_normalized, email_normalized, reason, source)
                VALUES (:corp, :norm, :email, CAST(:reason AS suppression_reason), :source)
                ON CONFLICT DO NOTHING
                """
            ),
            {"corp": corporate_number, "norm": norm, "email": email_n, "reason": reason, "source": source},
        )


async def mark_company_unsubscribed(
    *,
    token: str | None = None,
    workflow_id: str | None = None,
    corporate_number: str | None = None,
    email: str | None = None,
) -> int:
    """Đánh dấu company là 配信停止 (unsubscribe) → hiển thị trạng thái ở màn công ty.

    Khớp company theo (ưu tiên): token opt-out → workflow → 法人番号 → email (enrichment).
    Chỉ set khi chưa có (unsubscribed_at IS NULL). Trả số dòng cập nhật.
    """
    email_n = normalize_email(email) or ""
    async with engine.begin() as conn:
        res = await conn.execute(
            text(
                """
                UPDATE companies c SET unsubscribed_at = now()
                WHERE c.unsubscribed_at IS NULL AND (
                    (:token <> '' AND c.company_id = (
                        SELECT w.company_id FROM consent_records cr
                        JOIN workflows w ON w.workflow_id = cr.workflow_id
                        WHERE cr.token = :token))
                    OR (:wid <> '' AND c.company_id = (
                        SELECT company_id FROM workflows WHERE workflow_id = CAST(NULLIF(:wid, '') AS uuid)))
                    OR (:corp <> '' AND c.corporate_number = :corp)
                    OR (:email <> '' AND lower(c.enrichment->>'contact_email') = :email)
                )
                """
            ),
            {"token": token or "", "wid": workflow_id or "", "corp": corporate_number or "", "email": email_n},
        )
    return res.rowcount or 0


async def remove_suppression(corporate_number: str) -> int:
    async with engine.begin() as conn:
        res = await conn.execute(
            text("DELETE FROM suppression_list WHERE corporate_number = :corp"),
            {"corp": corporate_number},
        )
    return res.rowcount or 0
