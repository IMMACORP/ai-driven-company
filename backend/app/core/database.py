"""Async PostgreSQL connection — SQLAlchemy 2.0 async engine + session factory.

LangGraph checkpoints dùng `AsyncPostgresSaver` riêng (xem `app.main` lifespan);
engine ở đây phục vụ tầng API/app (workflows registry, KPI, audit...).
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

engine: AsyncEngine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_pre_ping=True,
)

async_session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
    engine,
    expire_on_commit=False,
    class_=AsyncSession,
)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency — yield một AsyncSession."""
    async with async_session_factory() as session:
        yield session


async def ping_db() -> bool:
    """Trả True nếu Postgres trả lời `SELECT 1`."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


async def dispose_engine() -> None:
    await engine.dispose()
