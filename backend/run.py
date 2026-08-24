"""Dev launcher — ép `SelectorEventLoop` trên Windows.

psycopg async (LangGraph `AsyncPostgresSaver`) không chạy được trên
`ProactorEventLoop` (loop mặc định của asyncio trên Windows). Lệnh CLI
`uvicorn app.main:app` tạo event loop *trước khi* import `app.main`, nên không
thể set policy từ trong app — phải set ở launcher này trước khi gọi `uvicorn.run`.

Trên Linux/macOS (production) khối `if` bị bỏ qua, giữ nguyên loop mặc định.

    uv run python run.py
"""

from __future__ import annotations

import asyncio
import os
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import uvicorn

if __name__ == "__main__":
    # Port 8001 khớp NEXT_PUBLIC_API_URL trong .env.local (Docker map 8001:8000).
    port = int(os.getenv("BACKEND_PORT", "8001"))
    uvicorn.run("app.main:app", host="127.0.0.1", port=port, reload=True)
