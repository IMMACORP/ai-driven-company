"""Bedrock Titan embedding (query-time) — cho RAG pgvector.

Dùng cùng model với embed job ([scripts/embed_case_studies.py]). Trả None nếu
lỗi/thiếu creds → caller fallback (id-based fetch).
"""

from __future__ import annotations

import asyncio
import json
import logging

from app.core.config import settings

logger = logging.getLogger("ai_revenue.llm")

EMBED_DIM = 1024


async def embed_text(text: str) -> list[float] | None:
    def _call() -> list[float]:
        import boto3

        client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        body = json.dumps({"inputText": text, "dimensions": EMBED_DIM, "normalize": True})
        resp = client.invoke_model(modelId=settings.bedrock_embed_model_id, body=body)
        return json.loads(resp["body"].read())["embedding"]

    try:
        return await asyncio.to_thread(_call)
    except Exception as exc:  # noqa: BLE001
        logger.warning("embed_text failed (fallback id-based): %s", exc)
        return None
