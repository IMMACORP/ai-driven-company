"""Auth API — login/logout/me cho login nội bộ (cookie session ký HMAC).

Public (KHÔNG qua guard require_user): /auth/login, /auth/logout. /auth/me tự
kiểm cookie để FE biết đã đăng nhập chưa.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import text

from app.core.config import settings
from app.core.database import engine
from app.core.security import (
    SESSION_COOKIE,
    require_user,
    session_max_age,
    sign_session,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=session_max_age(),
        httponly=True,
        samesite="lax",
        secure=settings.is_production,  # local http → False để cookie set được
        path="/",
    )


@router.post("/login")
async def login(body: LoginRequest, response: Response):
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    """
                    SELECT user_id, username, password_hash, display_name, role, is_active
                    FROM users WHERE username = :u
                    """
                ),
                {"u": body.username.strip()},
            )
        ).mappings().first()
    if not row or not row["is_active"] or not verify_password(body.password, row["password_hash"]):
        raise HTTPException(
            401, detail={"error": {"code": "INVALID_CREDENTIALS", "message": "Sai tài khoản hoặc mật khẩu"}}
        )
    _set_session_cookie(response, sign_session(str(row["user_id"]), row["username"]))
    return {"user": {"username": row["username"], "display_name": row["display_name"], "role": row["role"]}}


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"status": "ok"}


@router.get("/me")
async def me(user: dict = Depends(require_user)):
    return {"user": {"username": user.get("un")}}
