"""Runtime settings override."""

import pytest

from app.core import runtime_settings
from app.core.config import settings
from app.llm.client import resolve_thinking_and_effort


def test_adaptive_thinking_defaults_from_env(monkeypatch):
    runtime_settings._override_adaptive_thinking = None
    monkeypatch.setattr(settings, "bedrock_adaptive_thinking", True)
    assert runtime_settings.adaptive_thinking_enabled() is True

    monkeypatch.setattr(settings, "bedrock_adaptive_thinking", False)
    assert runtime_settings.adaptive_thinking_enabled() is False


@pytest.mark.asyncio
async def test_set_adaptive_thinking_override():
    runtime_settings._override_adaptive_thinking = None
    await runtime_settings.set_adaptive_thinking(False)
    assert runtime_settings.adaptive_thinking_enabled() is False
    await runtime_settings.set_adaptive_thinking(True)
    assert runtime_settings.adaptive_thinking_enabled() is True
    runtime_settings._override_adaptive_thinking = None


@pytest.mark.asyncio
async def test_assistant_thinking_gated_by_runtime(monkeypatch):
    from app.llm import client as llm_client

    async def _enabled():
        return True

    async def _disabled():
        return False

    monkeypatch.setattr(llm_client, "fetch_adaptive_thinking_enabled", _enabled)
    on, effort = await resolve_thinking_and_effort("assistant")
    assert on is True
    assert effort == "medium"

    monkeypatch.setattr(llm_client, "fetch_adaptive_thinking_enabled", _disabled)
    off, effort_off = await resolve_thinking_and_effort("assistant")
    assert off is False
    assert effort_off == "low"


@pytest.mark.asyncio
async def test_profiler_ignores_adaptive_toggle(monkeypatch):
    from app.llm import client as llm_client

    async def _enabled():
        return True

    monkeypatch.setattr(llm_client, "fetch_adaptive_thinking_enabled", _enabled)
    on, effort = await resolve_thinking_and_effort("profiler")
    assert on is False
    assert effort == "medium"
