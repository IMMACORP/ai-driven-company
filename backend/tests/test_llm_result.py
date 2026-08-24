"""LLMResult — thinking extraction."""

from app.llm.client import LLMResult


def test_thinking_text_from_content_blocks():
    payload = {
        "content": [
            {"type": "thinking", "thinking": "Analyze pain points first."},
            {"type": "text", "text": '{"fit_score": 80}'},
        ],
        "usage": {},
    }
    r = LLMResult(payload)
    assert r.thinking_text == "Analyze pain points first."
    assert "fit_score" in r.text


def test_thinking_text_empty_when_no_blocks():
    r = LLMResult({"content": [{"type": "text", "text": "ok"}], "usage": {}})
    assert r.thinking_text == ""
