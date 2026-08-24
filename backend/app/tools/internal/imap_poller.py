"""`poll_inbox` — IMAP Titan: bắt reply/bounce → resume ([04 § poll_inbox], [09 §4]).

Titan không có webhook → cron `/internal/jobs/inbound-poll`. Đọc UNSEEN, map
`In-Reply-To`/`References` → send_log.message_id → workflow_id; classify
reply/bounce(DSN)/ooo; bounce → suppress; reply → resume wait_response.
Thiếu Titan creds → no-op. stdlib imaplib trong thread.
"""

from __future__ import annotations

import asyncio
import email
import logging
import re
from typing import Any

from sqlalchemy import text

from app.core.config import settings
from app.core.database import engine
from app.tools.internal.suppression import add_suppression

logger = logging.getLogger("ai_revenue.imap")


def _classify(msg: email.message.Message) -> str:
    ctype = msg.get_content_type()
    if ctype == "multipart/report" and "delivery-status" in (msg.get("Content-Type", "")):
        return "bounce"
    subject = (msg.get("Subject") or "").lower()
    auto = msg.get("Auto-Submitted", "")
    if auto and auto != "no" or any(k in subject for k in ("automatic reply", "out of office", "自動応答", "不在")):
        return "ooo_autoreply"
    return "reply"


def _body_text(msg: email.message.Message) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                try:
                    return part.get_content()[:4000]
                except Exception:  # noqa: BLE001
                    continue
        return ""
    try:
        return (msg.get_content() or "")[:4000]
    except Exception:  # noqa: BLE001
        return ""


def _ref_message_ids(msg: email.message.Message) -> list[str]:
    refs: list[str] = []
    for h in ("In-Reply-To", "References"):
        v = msg.get(h)
        if v:
            refs += re.findall(r"<[^>]+>", v)
    return refs


async def _workflow_for(message_ids: list[str]) -> str | None:
    if not message_ids:
        return None
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text("SELECT workflow_id FROM send_log WHERE message_id = ANY(:ids) AND workflow_id IS NOT NULL LIMIT 1"),
                {"ids": message_ids},
            )
        ).first()
    return str(row[0]) if row and row[0] else None


async def poll_inbox() -> dict[str, Any]:
    """Quét UNSEEN, xử lý reply/bounce. Trả thống kê."""
    if not (settings.titan_email and settings.titan_password):
        return {"status": "skipped", "reason": "no_titan_creds", "processed": 0}

    def _fetch() -> list[bytes]:
        import imaplib

        out: list[bytes] = []
        with imaplib.IMAP4_SSL(settings.imap_host, settings.imap_port) as m:
            m.login(settings.titan_email, settings.titan_password)
            m.select("INBOX")
            typ, data = m.search(None, "UNSEEN")
            if typ != "OK":
                return out
            for num in data[0].split():
                t2, d2 = m.fetch(num, "(RFC822)")
                if t2 == "OK" and d2 and d2[0]:
                    out.append(d2[0][1])
        return out

    try:
        raws = await asyncio.to_thread(_fetch)
    except Exception as exc:  # noqa: BLE001
        logger.warning("IMAP poll failed: %s", exc)
        return {"status": "error", "error": str(exc), "processed": 0}

    from app.services.workflow_service import service

    replies = bounces = ooo = 0
    for raw in raws:
        msg = email.message_from_bytes(raw)
        kind = _classify(msg)
        wid = await _workflow_for(_ref_message_ids(msg))

        if kind == "bounce":
            bounces += 1
            # corp từ send_log của workflow → suppress
            if wid:
                async with engine.connect() as conn:
                    row = (
                        await conn.execute(
                            text("SELECT corporate_number, to_email FROM send_log WHERE workflow_id = CAST(:w AS uuid) LIMIT 1"),
                            {"w": wid},
                        )
                    ).first()
                if row:
                    await add_suppression(corporate_number=row[0], company_name=None, reason="bounced", source="imap_dsn")
        elif kind == "ooo_autoreply":
            ooo += 1
        else:  # reply
            replies += 1
            if wid:
                await service.handle_inbound_reply(wid, _body_text(msg))

    stats = {"status": "ok", "processed": len(raws), "replies": replies, "bounces": bounces, "ooo": ooo}
    logger.info("inbound-poll: %s", stats)
    return stats
