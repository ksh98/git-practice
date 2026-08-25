"""Tests for Step-3 mapping and Step-4 TOC design (mock LLM)."""

from __future__ import annotations

import types

from report_gen.pipeline import mapping
from report_gen.pipeline.llm_client import LMStudioClient
from report_gen.tests.fakes import _PPT_MD, _REPORT_MD, _TOC, ScriptedLLM
from report_gen.utils.config import LLMConfig


def _openai_response(text: str) -> object:
    msg = types.SimpleNamespace(content=text)
    return types.SimpleNamespace(
        choices=[types.SimpleNamespace(message=msg)],
        usage=types.SimpleNamespace(total_tokens=1, prompt_tokens=1, completion_tokens=0),
        model="fake",
    )


class _ScriptedOpenAI:
    """OpenAI-shaped fake returning a scripted sequence from create()."""

    def __init__(self, script):
        self._script = list(script)

        def create(**kwargs):
            item = self._script.pop(0)
            return _openai_response(item)

        self.chat = types.SimpleNamespace(
            completions=types.SimpleNamespace(create=create)
        )
        self.models = types.SimpleNamespace(list=lambda: types.SimpleNamespace(data=[]))


def test_generate_mapping_strips_fence_and_retries_on_bad_json():
    """First response is unparseable; the fenced retry is parsed into a list."""
    good = '```json\n[{"report_section_id": "S1.1", "source_slide_ids": ["SL-2"]}]\n```'
    fake = _ScriptedOpenAI(["이건 JSON이 아닙니다", good])
    cfg = LLMConfig(max_retries=1)
    client = LMStudioClient(cfg, openai_client=fake)
    client._sleep = lambda *_: None

    result = mapping.generate_mapping(_PPT_MD, _REPORT_MD, client, cfg)

    assert isinstance(result, list)
    assert result[0]["report_section_id"] == "S1.1"


def test_generate_mapping_accepts_object_wrapper():
    wrapped = '{"mapping": [{"report_section_id": "S1.1"}]}'
    fake = _ScriptedOpenAI([wrapped])
    cfg = LLMConfig(max_retries=1)
    client = LMStudioClient(cfg, openai_client=fake)
    result = mapping.generate_mapping(_PPT_MD, _REPORT_MD, client, cfg)
    assert result[0]["report_section_id"] == "S1.1"


def test_design_toc_returns_toc_dict():
    client = ScriptedLLM()
    cfg = LLMConfig()
    toc = mapping.design_toc(_REPORT_MD, [], _PPT_MD, client, cfg)
    assert "toc" in toc
    assert toc["toc"][0]["id"] == "S1"


def test_flatten_toc_returns_leaves_in_order():
    leaves = mapping.flatten_toc(_TOC)
    assert [s["id"] for s in leaves] == ["S1.1"]
    # Leaf carries an ancestor path for context.
    assert leaves[0]["path"] == ["서론", "시장 규모"]
