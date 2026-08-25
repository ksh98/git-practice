"""Fake LLM clients for environment-independent tests.

The pipeline depends only on the duck-typed ``chat`` / ``chat_json`` surface, so
these fakes fully substitute for :class:`LMStudioClient` without any network or
LM Studio dependency.  :class:`ScriptedLLM` routes responses by the
``[TASK:...]`` marker each prompt template starts with.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from report_gen.pipeline.llm_client import extract_json


@dataclass
class FakeResponse:
    """Minimal stand-in for :class:`LLMResponse` (only ``.text`` is used)."""

    text: str
    total_tokens: int = 42
    elapsed_s: float = 0.0


# Canonical normalized documents the scripted fake returns.
_PPT_MD = """## Slide 1: 회사 개요
<!-- id: SL-1 -->
회사 개요 본문
<!-- topic: 개요 --> <!-- keywords: 회사, 개요 -->

## Slide 2: 시장 규모
<!-- id: SL-2 -->
올해 시장 규모는 120억 원이다.
<!-- topic: 시장 --> <!-- keywords: 시장, 규모 -->

## Slide 3: 재무 성과
<!-- id: SL-3 -->
올해 매출은 120억 원이다.
<!-- topic: 재무 --> <!-- keywords: 매출, 성장률 -->
"""

_REPORT_MD = """## 1. 서론
<!-- id: S1 -->
작년 보고서 서론 본문.

## 1.1 시장 규모
<!-- id: S1.1 -->
작년 시장 규모는 100억 원이었다. (문체 참조용 원문)
"""

_MAPPING = [
    {
        "report_section_id": "S1.1",
        "report_section_title": "시장 규모",
        "source_slide_ids": ["SL-2"],
        "confidence": "high",
        "expansion_ratio": "2x",
    }
]

_TOC = {
    "toc": [
        {
            "id": "S1",
            "title": "서론",
            "children": [
                {
                    "id": "S1.1",
                    "title": "시장 규모",
                    "source_this_year_slides": ["SL-2"],
                    "last_year_reference": "S1.1",
                    "status": "carryover",
                    "note": "올해 수치 갱신",
                }
            ],
        }
    ]
}


class ScriptedLLM:
    """Deterministic fake keyed on the ``[TASK:...]`` marker in each prompt."""

    def __init__(self) -> None:
        #: Records (task, temperature) for each call, for assertions.
        self.calls: list[tuple[str, Any]] = []

    def _task(self, prompt: str) -> str:
        m = re.search(r"\[TASK:([a-z_]+)\]", prompt)
        return m.group(1) if m else "unknown"

    def chat(
        self, prompt: str, *, system: Any = None, temperature: Any = None, max_tokens: Any = None
    ) -> FakeResponse:
        task = self._task(prompt)
        self.calls.append((task, temperature))
        if task == "normalize_ppt":
            return FakeResponse(_PPT_MD)
        if task == "normalize_report":
            return FakeResponse(_REPORT_MD)
        if task == "generate_section":
            title = _extract(prompt, r"제목:\s*(.+)")
            return FakeResponse(
                f"## {title}\n\n올해 시장 규모는 120억 원(2025년 자료)으로 "
                f"100억 원(2024년 자료) 대비 증가했다."
            )
        if task == "verify_section":
            return FakeResponse("<!-- issues: 0 -->\n문제 없음")
        if task == "intro_conclusion":
            return FakeResponse(
                "===요약===\n요약 본문입니다.\n"
                "===서론===\n서론 본문입니다.\n"
                "===결론===\n결론 본문입니다."
            )
        if task == "style_unify":
            body = prompt.split("본문:\n", 1)[-1]
            return FakeResponse(body.strip())
        return FakeResponse("(fake)")

    def chat_json(
        self,
        prompt: str,
        *,
        system: Any = None,
        temperature: Any = None,
        max_tokens: Any = None,
        parse_retries: int = 2,
    ) -> Any:
        task = self._task(prompt)
        self.calls.append((task, temperature))
        if task == "last_year_mapping":
            return _MAPPING
        if task == "design_toc":
            return _TOC
        # Fallback: try to parse whatever the prompt implies (unused).
        return extract_json(prompt)


@dataclass
class ChunkRecordingLLM:
    """Fake that echoes chunk content as a heading; counts ``chat`` calls."""

    prefix: str = "H"
    calls: list[str] = field(default_factory=list)

    def chat(
        self, prompt: str, *, system: Any = None, temperature: Any = None, max_tokens: Any = None
    ) -> FakeResponse:
        self.calls.append(prompt)
        # Emit one heading per [Slide N]/[Page N] unit found in the chunk so the
        # merged output preserves a heading hierarchy across chunk boundaries.
        units = re.findall(r"\[(?:Slide|Page) (\d+)\]", prompt)
        lines = []
        for u in units:
            lines.append(f"## Section {u}\n<!-- id: S{u} -->\n본문 {u}")
        return FakeResponse("\n\n".join(lines) or "## Empty\n<!-- id: S0 -->")


def _extract(text: str, pattern: str) -> str:
    m = re.search(pattern, text)
    return m.group(1).strip() if m else ""
