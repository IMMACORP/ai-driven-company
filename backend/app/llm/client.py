"""Bedrock LLM client — invoke Claude 4.x qua boto3 bedrock-runtime.

[10-tooling-and-cost §2] + claude-api (Bedrock Messages API). Đặc điểm 4.x:
- KHÔNG `temperature`/`top_p`/`top_k` → dùng `output_config.effort`.
- Prompt caching: `cache_control: {type: ephemeral}` trên system block (≥ ngưỡng).
- Model ID prefix `anthropic.`; body cần `anthropic_version: bedrock-2023-05-31`.

invoke_model là sync (boto3) → chạy trong thread để không block event loop.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from app.core.config import settings
from app.core.runtime_settings import fetch_adaptive_thinking_enabled
from app.llm.routing import cache_min_tokens, resolve, supports_adaptive_thinking

logger = logging.getLogger("ai_revenue.llm")

BEDROCK_ANTHROPIC_VERSION = "bedrock-2023-05-31"
# xấp xỉ token ~ ký tự / 3.5 (JP/EN trộn) — chỉ để quyết có gắn cache_control
_CHARS_PER_TOKEN = 3.5


def _client():
    import boto3  # import lười

    return boto3.client("bedrock-runtime", region_name=settings.aws_region)


def _est_tokens(text: str) -> int:
    return int(len(text) / _CHARS_PER_TOKEN)


class LLMResult:
    def __init__(self, payload: dict[str, Any]):
        self.raw = payload
        self.usage = payload.get("usage", {})
        self.stop_reason = payload.get("stop_reason")
        self.text = "".join(
            b.get("text", "") for b in payload.get("content", []) if b.get("type") == "text"
        )

    @property
    def thinking_text(self) -> str:
        """Nội dung thinking blocks từ adaptive / extended thinking."""
        parts: list[str] = []
        for block in self.raw.get("content", []):
            if block.get("type") != "thinking":
                continue
            chunk = block.get("thinking") or block.get("text") or ""
            if chunk:
                parts.append(str(chunk))
        return "\n\n".join(parts)

    @property
    def cache_read_tokens(self) -> int:
        return self.usage.get("cache_read_input_tokens", 0)

    @property
    def cache_write_tokens(self) -> int:
        return self.usage.get("cache_creation_input_tokens", 0)


async def resolve_thinking_and_effort(
    agent: str, *, effort: str | None = None, thinking: bool = False,
) -> tuple[bool, str]:
    """Chuẩn hoá thinking + effort theo routing và runtime toggle."""
    _, cfg = resolve(agent)
    enabled = await fetch_adaptive_thinking_enabled()
    use_thinking = (thinking or cfg.thinking) and enabled
    resolved_effort = effort or (cfg.effort if use_thinking or not cfg.thinking else "low")
    return use_thinking, resolved_effort


async def invoke(
    *,
    agent: str,
    user_content: str,
    system: str | None = None,
    max_tokens: int | None = None,
    effort: str | None = None,
    thinking: bool = False,
    cache_system: bool = True,
    output_schema: dict[str, Any] | None = None,
    workflow_id: str | None = None,
) -> LLMResult:
    """Gọi model theo routing của `agent`. Trả LLMResult (text + usage).

    `output_schema`: JSON Schema → ép structured output (output_config.format).
    """
    model_id, cfg = resolve(agent)
    use_thinking, resolved_effort = await resolve_thinking_and_effort(agent, effort=effort, thinking=thinking)
    output_config: dict[str, Any] = {"effort": resolved_effort}
    if output_schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": output_schema}
    body: dict[str, Any] = {
        "anthropic_version": BEDROCK_ANTHROPIC_VERSION,
        "max_tokens": max_tokens or cfg.max_tokens,
        "messages": [{"role": "user", "content": [{"type": "text", "text": user_content}]}],
        "output_config": output_config,
    }
    if use_thinking:
        body["thinking"] = {"type": "adaptive"}

    if system:
        block: dict[str, Any] = {"type": "text", "text": system}
        # Chỉ cache khi bật + đủ ngưỡng token (dưới ngưỡng Bedrock im lặng không cache)
        if (
            settings.bedrock_use_prompt_cache
            and cache_system
            and _est_tokens(system) >= cache_min_tokens(agent)
        ):
            block["cache_control"] = {"type": "ephemeral"}
        body["system"] = [block]

    def _call() -> dict[str, Any]:
        resp = _client().invoke_model(modelId=model_id, body=json.dumps(body))
        return json.loads(resp["body"].read())

    import time

    t0 = time.monotonic()
    payload = await asyncio.to_thread(_call)
    latency_ms = int((time.monotonic() - t0) * 1000)
    result = LLMResult(payload)

    # Cost tracking + node_traces ([08-observability])
    from app.llm.cost import record_cost

    trace_detail: dict[str, Any] = {
        "status": "ok",
        "thinking_requested": use_thinking,
        "thinking_capable": supports_adaptive_thinking(agent),
        "effort": resolved_effort,
    }
    if result.thinking_text:
        trace_detail["thinking"] = result.thinking_text[:12_000]
    if result.text:
        trace_detail["output_preview"] = result.text[:800]

    await record_cost(
        agent=agent,
        model_id=model_id,
        tokens_in=result.usage.get("input_tokens", 0) or 0,
        tokens_out=result.usage.get("output_tokens", 0) or 0,
        workflow_id=workflow_id,
        node=agent,
        latency_ms=latency_ms,
        detail=trace_detail,
    )
    logger.info(
        "llm[%s] model=%s effort=%s thinking=%s in=%s out=%s cache_read=%s",
        agent,
        model_id,
        resolved_effort,
        use_thinking,
        result.usage.get("input_tokens"),
        result.usage.get("output_tokens"),
        result.cache_read_tokens,
    )
    return result
