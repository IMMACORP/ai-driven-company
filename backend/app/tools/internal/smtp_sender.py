"""`send_outbound_email` — SMTP Titan + idempotent send_log ([04 §send], [09 §5]).

- Idempotent: key = corporate_number:campaign:step; đã `sent` → no-op trả message_id cũ.
- Footer 特電法 + header `List-Unsubscribe`/`List-Unsubscribe-Post` → opt-out.
- Threading: `Message-ID` lưu lại; `In-Reply-To`/`References` cho follow-up.
- Titan SMTP 465 SSL (stdlib smtplib trong thread). Thiếu creds → lỗi (trừ SMTP_ALLOW_MOCK).
"""

from __future__ import annotations

import asyncio
import html
import logging
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Any

from sqlalchemy import text

from app.core.config import settings
from app.core.database import engine

logger = logging.getLogger("ai_revenue.smtp")

_SENDER_PLACEHOLDER = "{{sender_name}}"


def apply_sender_placeholders(text: str) -> str:
    """Thay `{{sender_name}}` bằng SENDER_NAME từ env (trước khi gửi SMTP)."""
    if _SENDER_PLACEHOLDER not in text:
        return text
    return text.replace(_SENDER_PLACEHOLDER, settings.resolved_sender_name)


# Chữ ký cuối mail — KHÔNG để LLM tự sinh (giữ ổn định giữa các lần gen), nhưng NỘI DUNG
# chữ ký lấy từ Prompt Master `prompts.keigo.system_v1` § `## 署名` → sửa ở màn Prompts,
# không phải sửa code. Thiếu section → fallback _DEFAULT_SIG_BODY.
# Separator là phần CẤU TRÚC (giữ trong code) → cắt chữ ký cũ luôn ổn định khi gen lại.
# {{sender_name}} vẫn là placeholder → thay bằng SENDER_NAME lúc gửi/preview.
_SIG_SEPARATOR = "-" * 70
SIG_SECTION = "## 署名"
_KEIGO_PROMPT_KEY = "prompts.keigo.system_v1"
_DEFAULT_SIG_BODY = f"{_SENDER_PLACEHOLDER}\nセール＆ マーケティング"


def split_signature_section(prompt_content: str) -> tuple[str, str]:
    """Tách prompt keigo thành (phần chỉ dẫn cho LLM, khối chữ ký).

    Khối chữ ký = các dòng sau `## 署名`, tới heading `## ` kế tiếp hoặc hết prompt.
    Không có section → trả (nguyên prompt, "").
    """
    lines = (prompt_content or "").splitlines()
    for i, line in enumerate(lines):
        if line.strip() == SIG_SECTION:
            sig: list[str] = []
            for nxt in lines[i + 1:]:
                if nxt.startswith("## "):
                    break
                sig.append(nxt)
            return "\n".join(lines[:i]).rstrip(), "\n".join(sig).strip()
    return prompt_content or "", ""


async def get_signature_body() -> str:
    """Nội dung chữ ký hiện hành (Prompt Master → fallback mặc định)."""
    from app.llm.prompt_repo import get_prompt  # import tại chỗ — tránh vòng import khi load module

    _, sig = split_signature_section(await get_prompt(_KEIGO_PROMPT_KEY))
    return sig or _DEFAULT_SIG_BODY


async def apply_signature(body: str) -> str:
    """Gắn chữ ký (lấy từ Prompt Master) vào cuối body. Idempotent: cắt chữ ký cũ
    (separator/placeholder ở cuối) trước khi thêm → gen lại / Self-Refine không nhân đôi."""
    b = (body or "").rstrip()
    idx = b.find(_SIG_SEPARATOR)
    if idx != -1:  # đã có block chữ ký cũ → bỏ từ separator trở đi
        b = b[:idx].rstrip()
    if b.endswith(_SENDER_PLACEHOLDER):  # template/LLM cũ kết bằng placeholder
        b = b[: -len(_SENDER_PLACEHOLDER)].rstrip()
    return f"{b}\n\n{_SIG_SEPARATOR}\n{await get_signature_body()}"


_LEGAL_FOOTER_BODY = (
    "サンプル合同会社\n"
    "東京都港区六本木3丁目16番12号六本木KSビル5F\n\n"
    "※本メールは過去にお名刺交換・弊社登壇イベントへのお申込み・弊社資料のダウンロード・"
    "お問い合わせをいただいた方にお送りしております。\n"
    "今後弊社からのご案内がご不要な場合は、お手数ですが以下より配信設定を変更ください。"
)


def resolved_legal_footer_body() -> str:
    """Nội dung footer 特電法 (SENDER_LEGAL_FOOTER override hoặc mặc định). Dùng cho
    cả email gửi lẫn preview Mail Review (single source)."""
    return settings.sender_legal_footer or _LEGAL_FOOTER_BODY


def _legal_footer(opt_out_url: str) -> str:
    return f"\n\n――――――――――\n{resolved_legal_footer_body()}\n\n配信設定を変更: {opt_out_url}"


def _email_html(body: str, opt_out_url: str) -> str:
    """Bản HTML (multipart/alternative): footer link là anchor '配信設定を変更' (ẩn URL)."""
    body_html = html.escape(apply_sender_placeholders(body)).replace("\n", "<br>")
    footer_html = html.escape(resolved_legal_footer_body()).replace("\n", "<br>")
    link = (
        f'<a href="{html.escape(opt_out_url, quote=True)}" '
        'style="color:#4f46e5;text-decoration:underline">配信設定を変更</a>'
    )
    return (
        '<div style="font-family:-apple-system,\'Hiragino Kaku Gothic ProN\','
        "'Yu Gothic',Meiryo,sans-serif;font-size:14px;line-height:1.8;color:#1a1d23\">"
        f"{body_html}"
        '<hr style="border:none;border-top:1px solid #e0e0e0;margin:20px 0">'
        f'<div style="font-size:12px;color:#666;line-height:1.7">{footer_html}<br><br>{link}</div>'
        "</div>"
    )


def _append_to_sent(msg: EmailMessage) -> None:
    """Lưu bản sao mail đã gửi vào thư mục Sent qua IMAP (chạy trong thread).

    SMTP chỉ chuyển thư đi, KHÔNG lưu vào Sent → webmail (Titan) không thấy mail đã
    gửi. IMAP APPEND bù lại việc này. Đánh dấu \\Seen (đã đọc, vì do mình gửi)."""
    import imaplib
    import time

    with imaplib.IMAP4_SSL(settings.imap_host, settings.imap_port, timeout=30) as m:
        m.login(settings.titan_email, settings.titan_password)
        m.append(
            settings.imap_sent_folder,
            "\\Seen",
            imaplib.Time2Internaldate(time.time()),
            msg.as_bytes(),
        )


async def _existing(idempotency_key: str) -> str | None:
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text("SELECT message_id FROM send_log WHERE idempotency_key = :k"),
                {"k": idempotency_key},
            )
        ).first()
    return row[0] if row else None


async def send_outbound_email(
    *,
    to_email: str,
    subject: str,
    body: str,
    workflow_id: str,
    corporate_number: str | None,
    idempotency_key: str,
    opt_out_token: str,
    in_reply_to: str | None = None,
) -> dict[str, Any]:
    """Gửi (hoặc mock) 1 mail, idempotent. Trả {message_id, sent_real, deduped}.

    `to_email` đã được `outbound_sender._resolve_recipient` phân giải (override
    reviewer / cờ demo / email đăng ký) — sender KHÔNG tự đổi địa chỉ nữa."""
    existing = await _existing(idempotency_key)
    if existing:
        logger.info("send_log hit → no resend (key=%s)", idempotency_key)
        return {"message_id": existing, "sent_real": False, "deduped": True}

    # Blacklist theo email (khách đã 配信停止/unsubscribe) → tuyệt đối không gửi lại.
    if to_email:
        from app.tools.internal.suppression import check_suppression

        if (await check_suppression(None, None, to_email))["suppressed"]:
            logger.info("blacklist hit → skip send to=%s (key=%s)", to_email, idempotency_key)
            return {"message_id": None, "sent_real": False, "deduped": False, "suppressed": True, "error": "email in blacklist"}

    from_addr = settings.outbound_from_email or settings.titan_email or "noreply@sample.local"
    domain = from_addr.split("@")[-1]
    message_id = make_msgid(domain=domain)
    opt_out_url = f"{settings.public_base_url}/compliance/opt-out/{opt_out_token}"
    full_body = apply_sender_placeholders(body) + _legal_footer(opt_out_url)

    has_creds = bool(settings.titan_email and settings.titan_password)
    sent_real = False
    error = None

    if not has_creds:
        if settings.smtp_allow_mock:
            logger.info("SMTP mock (SMTP_ALLOW_MOCK) key=%s to=%s", idempotency_key, to_email)
        else:
            error = "SMTP chưa cấu hình: đặt TITAN_EMAIL và TITAN_PASSWORD trong .env.local"
            logger.error("%s (key=%s)", error, idempotency_key)
    elif to_email:
        msg = EmailMessage()
        msg["From"] = f"{settings.resolved_sender_name} <{from_addr}>"
        msg["To"] = to_email
        # Cc giám sát (OUTBOUND_CC_EMAIL, có thể nhiều địa chỉ ngăn cách dấu phẩy).
        # send_message tự đưa Cc vào danh sách nhận (envelope); header Cc GIỮ NGUYÊN
        # → người nhận THẤY địa chỉ Cc.
        cc = (settings.outbound_cc_email or "").strip()
        if cc:
            msg["Cc"] = ", ".join(a.strip() for a in cc.split(",") if a.strip())
        msg["Subject"] = subject
        msg["Message-ID"] = message_id
        msg["Date"] = formatdate(localtime=True)
        msg["List-Unsubscribe"] = f"<{opt_out_url}>"
        msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to
            msg["References"] = in_reply_to
        msg.set_content(full_body)
        # HTML alternative: '配信設定を変更' hiển thị dạng anchor (ẩn URL). Client
        # không đọc HTML sẽ fallback text/plain (đã có URL nhìn thấy được).
        msg.add_alternative(_email_html(body, opt_out_url), subtype="html")

        def _smtp_send() -> None:
            import smtplib

            with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=30) as s:
                s.login(settings.titan_email, settings.titan_password)
                s.send_message(msg)

        try:
            await asyncio.to_thread(_smtp_send)
            sent_real = True
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
            logger.warning("SMTP send failed (key=%s): %s", idempotency_key, exc)

        # Lưu bản sao vào thư mục Sent qua IMAP (SMTP không tự lưu). Best-effort:
        # lỗi ở đây KHÔNG làm hỏng việc gửi (mail đã đi). Log để hiện ở Audit.
        if sent_real and settings.imap_sent_folder:
            try:
                await asyncio.to_thread(_append_to_sent, msg)
            except Exception as exc:  # noqa: BLE001
                logger.warning("IMAP save-to-Sent failed (key=%s, folder=%s): %s",
                               idempotency_key, settings.imap_sent_folder, exc)
    elif has_creds:
        error = "Thiếu địa chỉ người nhận (to_email)"

    # Ghi ledger: mock/gửi thành công/lỗi SMTP. Bỏ qua khi thiếu creds (cho phép retry).
    log_status: str | None = None
    if sent_real:
        log_status = "sent"
    elif settings.smtp_allow_mock and not has_creds:
        log_status = "sent"
    elif has_creds and error:
        log_status = "error"

    if log_status:
        try:
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        """
                        INSERT INTO send_log (idempotency_key, workflow_id, corporate_number, to_email, message_id, status)
                        VALUES (:k, CAST(:wid AS uuid), :corp, :to, :mid, :status)
                        ON CONFLICT (idempotency_key) DO NOTHING
                        """
                    ),
                    {
                        "k": idempotency_key,
                        "wid": workflow_id,
                        "corp": corporate_number,
                        "to": to_email,
                        "mid": message_id,
                        "status": log_status,
                    },
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("send_log insert skipped (key=%s): %s", idempotency_key, exc)

    return {"message_id": message_id, "sent_real": sent_real, "deduped": False, "error": error}
