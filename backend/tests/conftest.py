"""Pytest fixtures — graph tests dùng SMTP mock, không cần Titan mailbox."""

from __future__ import annotations

import pytest

import app.core.config as config_mod
import app.tools.internal.smtp_sender as smtp_mod


@pytest.fixture(autouse=True)
def _smtp_allow_mock(monkeypatch):
    monkeypatch.setenv("SMTP_ALLOW_MOCK", "true")
    monkeypatch.setenv("TITAN_EMAIL", "")
    monkeypatch.setenv("TITAN_PASSWORD", "")
    config_mod.get_settings.cache_clear()
    fresh = config_mod.get_settings()
    monkeypatch.setattr(config_mod, "settings", fresh)
    monkeypatch.setattr(smtp_mod, "settings", fresh)
    yield
    config_mod.get_settings.cache_clear()
