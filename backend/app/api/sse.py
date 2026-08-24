"""SSE — realtime events (in-process broker + `GET /events/stream`).

Mounted ở root (`/events/stream`, ngoài `/api/v1`) — khớp NEXT_PUBLIC_SSE_URL.
Mỗi node append event vào `state.events`; WorkflowService publish lên broker.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request
from sse_starlette.sse import EventSourceResponse


class EventBroker:
    """Fan-out đơn giản: mỗi subscriber một asyncio.Queue."""

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue] = set()

    async def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    async def publish(self, event: dict[str, Any]) -> None:
        for q in list(self._subscribers):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass


broker = EventBroker()

router = APIRouter()


@router.get("/events/stream")
async def events_stream(request: Request, workflow_id: str | None = None, event_types: str | None = None):
    """SSE stream — filter optional theo workflow_id / event_types (comma)."""
    wanted = {t.strip() for t in event_types.split(",")} if event_types else None
    queue = await broker.subscribe()

    async def gen() -> AsyncIterator[dict]:
        try:
            # comment khởi tạo để client biết kết nối mở
            yield {"event": "ready", "data": "ok"}
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield {"event": "ping", "data": "{}"}
                    continue
                if workflow_id and event.get("workflow_id") != workflow_id:
                    continue
                if wanted and event.get("type") not in wanted:
                    continue
                yield {
                    "event": event.get("type", "message"),
                    "id": event.get("id"),
                    "data": json.dumps(event, default=str, ensure_ascii=False),
                }
        finally:
            broker.unsubscribe(queue)

    return EventSourceResponse(gen())
