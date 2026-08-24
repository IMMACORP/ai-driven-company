"""FastAPI entrypoint — AI Revenue Squad backend.

M0 scaffolding: app factory, CORS, lifespan (LangGraph checkpointer setup),
liveness `/health` + readiness `/ready`. Các router nghiệp vụ (/api/v1/*) được
thêm dần từ Milestone 1.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.compliance_public import router as compliance_public_router
from app.api.internal import router as internal_router
from app.api.sse import router as sse_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.router import api_router, public_router
from app.core.bedrock import ping_bedrock
from app.core.config import settings
from app.core.database import dispose_engine, ping_db
from app.core.schema_compat import apply_observability_patches
from app.core.security import require_user
from app.graph.runtime import runtime

logging.basicConfig(level=settings.log_level.upper())
logger = logging.getLogger("ai_revenue")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: setup LangGraph checkpoint tables (best-effort). Shutdown: dispose engine."""
    # Bắt log lỗi/cảnh báo ứng dụng vào DB (app_logs) → hiển thị ở màn Audit.
    from app.core.log_capture import log_capture

    try:
        log_capture.install()
        await log_capture.start()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Log capture start skipped: %s", exc)

    try:
        await runtime.startup()
        logger.info("LangGraph checkpoint tables ready + graph compiled")
    except Exception as exc:  # local có thể chưa có DB khi /health được gọi
        logger.warning("Graph runtime startup skipped: %s", exc)

    try:
        await apply_observability_patches()
    except Exception as exc:
        logger.warning("Schema compat skipped: %s", exc)

    try:
        from app.core.runtime_settings import load_runtime_settings

        await load_runtime_settings()
    except Exception as exc:
        logger.warning("Runtime settings load skipped: %s", exc)

    if settings.titan_email and settings.titan_password:
        logger.info("Outbound SMTP: Titan configured (%s)", settings.titan_email)
    elif settings.smtp_allow_mock:
        logger.warning("Outbound SMTP: mock mode (SMTP_ALLOW_MOCK=true)")
    else:
        logger.warning(
            "Outbound SMTP: chưa cấu hình — đặt TITAN_EMAIL/TITAN_PASSWORD trong .env.local để gửi thật"
        )

    yield

    try:
        from app.core.log_capture import log_capture

        await log_capture.stop()
    except Exception:  # noqa: BLE001
        pass
    await runtime.shutdown()
    await dispose_engine()


app = FastAPI(
    title="AI Revenue Squad API",
    version="0.1.0",
    openapi_url=None if settings.is_production else "/openapi.json",
    docs_url=None if settings.is_production else "/docs",
    lifespan=lifespan,
)

api_logger = logging.getLogger("ai_revenue.api")


# Định nghĩa TRƯỚC CORS → CORS bọc ngoài, thêm header vào cả response lỗi 500.
@app.middleware("http")
async def _api_error_capture(request, call_next):
    """Ghi lỗi 5xx của API vào `app_logs` dưới logger 'ai_revenue.api' → màn Audit
    hiển thị với loại 'api'. Bắt cả exception chưa xử lý lẫn response ≥500.

    Trả về khi lỗi (không re-raise) nên Starlette không log trùng qua uvicorn.error.
    """
    if not request.url.path.startswith("/api/"):
        return await call_next(request)
    try:
        response = await call_next(request)
    except Exception as exc:  # noqa: BLE001 — log kèm traceback rồi trả 500 gọn (không lộ nội bộ)
        api_logger.error("API 500 %s %s", request.method, request.url.path, exc_info=exc)
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "INTERNAL_ERROR", "message": "Internal server error"}},
        )
    if response.status_code >= 500:
        api_logger.error("API %s %s %s", response.status_code, request.method, request.url.path)
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Auth + public (ping/config) KHÔNG guard; router nghiệp vụ yêu cầu đăng nhập.
app.include_router(auth_router, prefix="/api/v1")  # /api/v1/auth/* (login/logout/me)
app.include_router(public_router, prefix="/api/v1")  # /api/v1/ping, /config/public
app.include_router(api_router, prefix="/api/v1", dependencies=[Depends(require_user)])
app.include_router(sse_router)  # /events/stream (ngoài /api/v1, không guard — EventSource dùng cookie)
app.include_router(internal_router)  # /internal/jobs/* (X-Internal-Job-Key)
app.include_router(compliance_public_router)  # /compliance/opt-out/{token} (public)


@app.get("/health", tags=["ops"])
async def health() -> dict[str, str]:
    """Liveness — process up. Public (ALB)."""
    return {"status": "ok", "env": settings.app_env}


@app.get("/ready", tags=["ops"])
async def ready():
    """Readiness — Postgres + Bedrock reachability. Internal."""
    db_ok = await ping_db()
    bedrock_ok = await ping_bedrock()
    ready = db_ok  # Bedrock optional ở local — không chặn readiness
    status_code = 200 if ready else 503
    from fastapi.responses import JSONResponse

    return JSONResponse(
        status_code=status_code,
        content={
            "ready": ready,
            "checks": {"database": db_ok, "bedrock": bedrock_ok},
        },
    )
