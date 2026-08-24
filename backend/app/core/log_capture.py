"""DB log capture — ghi log lỗi/cảnh báo cấp ứng dụng vào bảng `app_logs`
để hiển thị ở màn Audit logs.

Cách hoạt động (không chặn request, an toàn từ mọi thread):
- `_DBLogHandler` gắn vào root logger, `emit()` chỉ đẩy record vào 1 `queue.Queue`
  (thread-safe, non-blocking) → cực nhẹ, không bao giờ ném.
- 1 task nền `_run()` drain queue theo lô rồi batch-insert qua asyncpg engine.
- Bắt: WARNING+ của logger "ai_revenue.*" và ERROR+ toàn cục (gồm exception /
  HTTP 5xx do uvicorn/starlette log). Insert lỗi bị nuốt (chống đệ quy logging).
"""

from __future__ import annotations

import asyncio
import json
import logging
import queue
import traceback as _tb
from typing import Any

from sqlalchemy import text

from app.core.database import engine

_CAPTURE_MIN = logging.WARNING
_MAX_QUEUE = 2000
_BATCH = 200
_SELF_LOGGER = "ai_revenue.logcapture"

_INSERT_SQL = text(
    """
    INSERT INTO app_logs (level, logger, message, source, detail)
    VALUES (:level, :logger, :message, :source, CAST(:detail AS jsonb))
    """
)


def _should_capture(record: logging.LogRecord) -> bool:
    if record.name.startswith(_SELF_LOGGER):
        return False  # không tự bắt log của chính module này → chống đệ quy
    # WARNING+ cho log ứng dụng; ERROR+ cho mọi nguồn khác (uvicorn/starlette 5xx…)
    if record.name.startswith("ai_revenue"):
        return record.levelno >= _CAPTURE_MIN
    return record.levelno >= logging.ERROR


class _DBLogHandler(logging.Handler):
    def __init__(self, q: "queue.Queue[dict[str, Any]]") -> None:
        super().__init__(level=_CAPTURE_MIN)
        self._q = q

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if not _should_capture(record):
                return
            detail: dict[str, Any] = {}
            if record.exc_info:
                exc_type = record.exc_info[0]
                detail["exc_type"] = getattr(exc_type, "__name__", str(exc_type))
                detail["traceback"] = "".join(_tb.format_exception(*record.exc_info))[:8000]
            self._q.put_nowait(
                {
                    "level": record.levelname,
                    "logger": record.name,
                    "message": record.getMessage()[:4000],
                    "source": f"{record.module}:{record.funcName}:{record.lineno}",
                    "detail": json.dumps(detail, ensure_ascii=False, default=str),
                }
            )
        except Exception:  # noqa: BLE001 — handler TUYỆT ĐỐI không được ném
            pass


class LogCapture:
    def __init__(self) -> None:
        self._q: "queue.Queue[dict[str, Any]]" = queue.Queue(maxsize=_MAX_QUEUE)
        self._handler: _DBLogHandler | None = None
        self._task: asyncio.Task | None = None
        self._stop = False

    def install(self) -> None:
        """Gắn handler vào root logger (idempotent)."""
        if self._handler is not None:
            return
        self._handler = _DBLogHandler(self._q)
        logging.getLogger().addHandler(self._handler)

    async def start(self) -> None:
        self._stop = False
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self._stop = True
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=3)
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                pass
        if self._handler is not None:
            logging.getLogger().removeHandler(self._handler)
            self._handler = None
        # flush nốt phần còn lại
        rest = self._drain(block=False)
        if rest:
            await self._insert(rest)

    def _drain(self, block: bool = True) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if block:
            try:
                out.append(self._q.get(timeout=1.0))
            except queue.Empty:
                return out
        for _ in range(_BATCH - len(out)):
            try:
                out.append(self._q.get_nowait())
            except queue.Empty:
                break
        return out

    async def _run(self) -> None:
        while not self._stop:
            batch = await asyncio.to_thread(self._drain, True)
            if batch:
                await self._insert(batch)

    async def _insert(self, batch: list[dict[str, Any]]) -> None:
        try:
            async with engine.begin() as conn:
                await conn.execute(_INSERT_SQL, batch)
        except Exception:  # noqa: BLE001 — nuốt: không log để tránh đệ quy
            pass


log_capture = LogCapture()
