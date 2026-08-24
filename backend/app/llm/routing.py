"""Model routing — agent/node → model tier + effort + max_tokens.

Canonical: [03-agent-prompts § Cấu hình model & routing] + [10-tooling-and-cost §2].
Claude 4.x: KHÔNG `temperature`; điều khiển bằng `output_config.effort`.
Model ID Bedrock có prefix `anthropic.` (lấy từ settings).
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import settings

OPUS = "opus"
SONNET = "sonnet"
HAIKU = "haiku"


@dataclass(frozen=True)
class RouteConfig:
    tier: str
    effort: str  # low | medium | high | max
    max_tokens: int
    thinking: bool = False  # adaptive thinking → lưu vào node_traces.detail


# Bảng routing (03 § Cấu hình model & routing)
_ROUTES: dict[str, RouteConfig] = {
    "senses": RouteConfig(HAIKU, "low", 1024),
    "profiler": RouteConfig(SONNET, "medium", 2048),
    "keigo_copywriter": RouteConfig(OPUS, "medium", 2048),
    "pitch_architect": RouteConfig(SONNET, "medium", 4096),
    "critic_grounding": RouteConfig(HAIKU, "low", 1024),
    "critic_keigo_judge": RouteConfig(SONNET, "low", 1024),
    "followup": RouteConfig(SONNET, "medium", 2048),
    "sdr_classify": RouteConfig(HAIKU, "low", 1024),
    "sdr_reply": RouteConfig(SONNET, "medium", 2048),
    "investigator": RouteConfig(SONNET, "low", 2048),  # Company Investigate — extract profile từ web
    "planner": RouteConfig(OPUS, "high", 4096),
    "assistant": RouteConfig(SONNET, "medium", 1536, thinking=True),  # Agent Console
}

_DEFAULT = RouteConfig(HAIKU, "low", 1024)

# Haiku/Opus ≥ 4096 token, Sonnet ≥ 2048 mới cache (ngưỡng tối thiểu Bedrock)
CACHE_MIN_TOKENS = {OPUS: 4096, HAIKU: 4096, SONNET: 2048}


def _model_id(tier: str) -> str:
    return {
        OPUS: settings.bedrock_model_opus,
        SONNET: settings.bedrock_model_sonnet,
        HAIKU: settings.bedrock_model_haiku,
    }[tier]


def resolve(agent: str) -> tuple[str, RouteConfig]:
    """Trả (model_id, RouteConfig) cho agent/node."""
    cfg = _ROUTES.get(agent, _DEFAULT)
    return _model_id(cfg.tier), cfg


def supports_adaptive_thinking(agent: str) -> bool:
    """Agent có hỗ trợ adaptive thinking (theo routing)."""
    return _ROUTES.get(agent, _DEFAULT).thinking


def cache_min_tokens(agent: str) -> int:
    cfg = _ROUTES.get(agent, _DEFAULT)
    return CACHE_MIN_TOKENS.get(cfg.tier, 4096)
