"""Tests Prompt Master wiring — get_prompt_or_fallback."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from app.llm import prompt_repo


@pytest.mark.asyncio
async def test_get_prompt_or_fallback_uses_db_content():
    with patch.object(prompt_repo, "get_prompt", new_callable=AsyncMock, return_value="  from DB  "):
        assert await prompt_repo.get_prompt_or_fallback("prompts.profiler.system_v1", "fallback") == "from DB"


@pytest.mark.asyncio
async def test_get_prompt_or_fallback_empty_uses_fallback():
    with patch.object(prompt_repo, "get_prompt", new_callable=AsyncMock, return_value=""):
        assert await prompt_repo.get_prompt_or_fallback("prompts.profiler.system_v1", "fallback") == "fallback"
