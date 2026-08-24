"""Trang 配信停止 (unsubscribe) công khai — ngoài /api/v1, không auth.

Link trong footer email trỏ tới GET /compliance/opt-out/{token} (hiển thị trang
xác nhận). Bấm nút → POST cùng URL: ghi consent_records.opted_out_at + đưa EMAIL
vào blacklist (suppression_list) để KHÔNG gửi lại. POST cũng phục vụ one-click
List-Unsubscribe-Post ([09 § API], [06]).
"""

from __future__ import annotations

import html

from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from sqlalchemy import text

from app.core.database import engine
from app.tools.internal.suppression import add_suppression, mark_company_unsubscribed

router = APIRouter(tags=["compliance"])

_STYLE = """
  :root{color-scheme:light dark}
  *{box-sizing:border-box}
  body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
       background:#f4f5f7;font-family:-apple-system,"Hiragino Kaku Gothic ProN","Yu Gothic",Meiryo,sans-serif;
       color:#1a1d23;padding:24px}
  .card{background:#fff;max-width:520px;width:100%;border:1px solid #e6e8ec;border-radius:16px;
        padding:32px 28px;box-shadow:0 8px 30px rgba(0,0,0,.06)}
  h1{font-size:20px;margin:0 0 12px}
  p{font-size:14px;line-height:1.7;color:#48505b;margin:0 0 12px}
  .email{font-weight:600;color:#1a1d23}
  button{appearance:none;border:0;border-radius:10px;background:#4f46e5;color:#fff;
         font-size:15px;font-weight:600;padding:12px 20px;cursor:pointer;width:100%;margin-top:8px}
  button:hover{background:#4338ca}
  .muted{font-size:12px;color:#8a929e;margin-top:16px}
  .ok{color:#15803d;font-weight:600}
"""


def _page(title: str, inner: str, status: int = 200) -> HTMLResponse:
    doc = (
        '<!doctype html><html lang="ja"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{html.escape(title)}</title><style>{_STYLE}</style></head>"
        f'<body><div class="card">{inner}</div></body></html>'
    )
    return HTMLResponse(doc, status_code=status)


async def _lookup(token: str):
    async with engine.connect() as conn:
        return (
            await conn.execute(
                text("SELECT corporate_number, email, opted_out_at FROM consent_records WHERE token = :t"),
                {"t": token},
            )
        ).first()


_INVALID = _page(
    "配信設定",
    "<h1>リンクが無効です</h1><p>お手数ですが、メール本文のリンクを再度ご確認ください。</p>",
    status=404,
)
_DONE = _page(
    "配信停止済み",
    '<h1 class="ok">配信停止済みです</h1><p>すでに配信停止のお手続きが完了しております。'
    "今後、弊社からの営業メールをお送りすることはありません。</p>",
)


@router.get("/compliance/opt-out/{token}", response_class=HTMLResponse)
async def opt_out_page(token: str):
    row = await _lookup(token)
    if row is None:
        return _INVALID
    if row.opted_out_at is not None:
        return _DONE
    email = html.escape(row.email or "ご登録のアドレス")
    inner = (
        "<h1>配信設定の変更</h1>"
        f'<p><span class="email">{email}</span> 宛の弊社からのメール配信を停止します。</p>'
        "<p>よろしければ下のボタンを押してください。</p>"
        '<form method="post"><button type="submit">配信を停止する</button></form>'
        '<p class="muted">※誤ってこのページを開かれた場合は、このまま閉じていただければ配信は継続されます。</p>'
    )
    return _page("配信設定の変更", inner)


@router.post("/compliance/opt-out/{token}", response_class=HTMLResponse)
async def opt_out_submit(token: str):
    async with engine.begin() as conn:
        row = (
            await conn.execute(
                text(
                    """
                    UPDATE consent_records SET opted_out_at = now()
                    WHERE token = :t AND opted_out_at IS NULL
                    RETURNING corporate_number, email
                    """
                ),
                {"t": token},
            )
        ).first()

    if row is None:
        # token không tồn tại → invalid; đã opt-out trước đó → vẫn đảm bảo blacklist
        existing = await _lookup(token)
        if existing is None:
            return _INVALID
        await add_suppression(
            corporate_number=existing.corporate_number, company_name=None,
            reason="opted_out", source="unsubscribe", email=existing.email,
        )
        await mark_company_unsubscribed(
            token=token, corporate_number=existing.corporate_number, email=existing.email
        )
        return _DONE

    # Đưa email (+ corporate_number) vào blacklist → lần sau không gửi nữa.
    await add_suppression(
        corporate_number=row.corporate_number, company_name=None,
        reason="opted_out", source="unsubscribe", email=row.email,
    )
    # Đánh dấu company 配信停止 → hiển thị trạng thái ở màn công ty.
    await mark_company_unsubscribed(token=token, corporate_number=row.corporate_number, email=row.email)
    return _page(
        "配信停止完了",
        '<h1 class="ok">配信を停止しました</h1><p>今後、弊社からの営業メールをお送りすることはありません。</p>'
        "<p>ご確認いただきありがとうございました。</p>",
    )
