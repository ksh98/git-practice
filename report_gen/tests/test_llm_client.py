"""Tests for the LM Studio client wrapper (all mocked, no network)."""

from __future__ import annotations

import types

import pytest

from report_gen.pipeline.llm_client import (
    ContextOverflowError,
    JSONParseError,
    LMStudioClient,
    LLMError,
    estimate_tokens,
    extract_json,
)
from report_gen.utils.config import LLMConfig


# -- helpers ----------------------------------------------------------------
def _make_openai_response(text: str, total: int = 10) -> object:
    """Build an object shaped like an OpenAI chat completion response."""
    message = types.SimpleNamespace(content=text)
    choice = types.SimpleNamespace(message=message)
    usage = types.SimpleNamespace(prompt_tokens=5, completion_tokens=5, total_tokens=total)
    return types.SimpleNamespace(choices=[choice], usage=usage, model="fake-model")


class FakeCompletions:
    """Records calls and returns/raises per a scripted sequence."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeOpenAI:
    """Fake OpenAI client exposing ``chat.completions.create`` and ``models``."""

    def __init__(self, script, models=None):
        self.chat = types.SimpleNamespace(completions=FakeCompletions(script))
        self.models = types.SimpleNamespace(
            list=lambda: types.SimpleNamespace(
                data=[types.SimpleNamespace(id=m) for m in (models or [])]
            )
        )


def _client(script, models=None, backoff_base=2.0, **cfg_kwargs):
    cfg = LLMConfig(**cfg_kwargs)
    fake = FakeOpenAI(script, models=models)
    client = LMStudioClient(cfg, openai_client=fake, backoff_base=backoff_base)
    return client, fake


# -- extract_json -----------------------------------------------------------
def test_extract_json_plain():
    assert extract_json('{"a": 1}') == {"a": 1}


def test_extract_json_fenced():
    text = 'Here you go:\n```json\n[{"x": 2}]\n```\nDone.'
    assert extract_json(text) == [{"x": 2}]


def test_extract_json_embedded_region():
    text = 'prefix {"k": [1, 2, 3]} suffix'
    assert extract_json(text) == {"k": [1, 2, 3]}


def test_extract_json_failure_raises():
    with pytest.raises(JSONParseError):
        extract_json("no json here at all")


# -- estimate_tokens --------------------------------------------------------
def test_estimate_tokens_scales_with_length():
    assert estimate_tokens("") == 0
    assert estimate_tokens("a" * 25) == 10


# -- retry / backoff --------------------------------------------------------
def test_chat_retries_with_exponential_backoff():
    """Two transient failures then success; backoff sleeps are 2 then 4."""
    script = [
        RuntimeError("boom1"),
        RuntimeError("boom2"),
        _make_openai_response("ok"),
    ]
    client, fake = _client(script, max_retries=3, backoff_base=2.0)
    slept: list[float] = []
    client._sleep = slept.append  # capture backoff waits

    resp = client.chat("hi")

    assert resp.text == "ok"
    assert len(fake.chat.completions.calls) == 3
    assert slept == [2.0, 4.0]  # 2**1, 2**2


def test_chat_raises_after_exhausting_retries():
    script = [RuntimeError("x"), RuntimeError("y")]
    client, _ = _client(script, max_retries=2, backoff_base=1.0)
    client._sleep = lambda *_: None
    with pytest.raises(LLMError):
        client.chat("hi")


# -- JSON parse retry -------------------------------------------------------
def test_chat_json_reparses_with_lower_temperature():
    """A bad JSON response is retried at a lower temperature, then parses."""
    script = [
        _make_openai_response("not json"),
        _make_openai_response('{"ok": true}'),
    ]
    client, fake = _client(script, max_retries=1, temperature=0.5)

    result = client.chat_json("give me json", parse_retries=1)

    assert result == {"ok": True}
    temps = [c["temperature"] for c in fake.chat.completions.calls]
    assert temps[0] == 0.5
    assert temps[1] < temps[0]  # temperature lowered on the retry


def test_chat_json_gives_up_after_retries():
    script = [
        _make_openai_response("nope"),
        _make_openai_response("still nope"),
    ]
    client, _ = _client(script, max_retries=1, temperature=0.2)
    with pytest.raises(JSONParseError):
        client.chat_json("json please", parse_retries=1)


# -- context overflow -------------------------------------------------------
def test_context_overflow_detected_before_request():
    """A prompt larger than the context budget raises before any API call."""
    client, fake = _client([], context_length=100, max_tokens=50)
    big_prompt = "x" * 1000  # ~400 estimated tokens > (100 - 50)
    with pytest.raises(ContextOverflowError):
        client.chat(big_prompt)
    assert fake.chat.completions.calls == []  # never called the API


# -- connection test --------------------------------------------------------
def test_test_connection_returns_model_ids():
    client, _ = _client([], models=["qwen2.5-32b-instruct", "other"])
    ids = client.test_connection()
    assert "qwen2.5-32b-instruct" in ids


def test_test_connection_wraps_errors():
    cfg = LLMConfig()

    class Boom:
        @property
        def models(self):
            raise RuntimeError("down")

    client = LMStudioClient(cfg, openai_client=Boom())
    with pytest.raises(LLMError):
        client.test_connection()
