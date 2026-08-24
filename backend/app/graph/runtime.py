"""Graph runtime — giữ compiled graph + AsyncPostgresSaver suốt vòng đời app.

`startup()` gọi từ FastAPI lifespan: mở checkpointer (pool psycopg), setup bảng
checkpoint, compile graph theo `GRAPH_PHASE`. `shutdown()` đóng pool.
"""

from __future__ import annotations

import logging

from app.core.config import settings
from app.graph.graph import GRAPH_VERSION, build_outbound_graph

logger = logging.getLogger("ai_revenue.graph")


class GraphRuntime:
    def __init__(self) -> None:
        self._saver_cm = None
        self.saver = None
        self.graph = None
        self.graph_version = GRAPH_VERSION

    async def startup(self) -> None:
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        self._saver_cm = AsyncPostgresSaver.from_conn_string(settings.checkpointer_dsn)
        self.saver = await self._saver_cm.__aenter__()
        await self.saver.setup()
        self.graph = build_outbound_graph(self.saver, settings.graph_phase)
        logger.info("Graph compiled (phase=%s, version=%s)", settings.graph_phase, GRAPH_VERSION)

    async def shutdown(self) -> None:
        if self._saver_cm is not None:
            await self._saver_cm.__aexit__(None, None, None)
            self._saver_cm = None
            self.saver = None
            self.graph = None


runtime = GraphRuntime()
