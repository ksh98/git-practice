"""Step 2: normalize parsed documents into structured markdown via the LLM.

Each source document is rendered to a plain-text form, split into chunks that
fit the model context (chunking on slide/page boundaries so a unit is never
cut in half), normalized by the LLM one chunk at a time, and the chunk outputs
are concatenated.  The prompts (``normalize_ppt.txt`` / ``normalize_report.txt``)
carry the tagging rules (heading ids, slide ids, topic/keyword tags).
"""

from __future__ import annotations

from typing import Any, Callable, Optional, Sequence

from report_gen.pipeline.llm_client import estimate_tokens
from report_gen.pipeline.parsers import PageData, SlideData
from report_gen.utils.config import LLMConfig
from report_gen.utils.prompt_loader import PromptLibrary, default_library

ProgressCB = Optional[Callable[[str], None]]

# Default per-chunk token budget for normalization input (spec: ~40K).
DEFAULT_CHUNK_TOKENS = 40_000


def slide_to_text(slide: SlideData) -> str:
    """Render one slide to a plain-text block for the normalize prompt."""
    parts = [f"[Slide {slide.number}]"]
    if slide.title:
        parts.append(f"Title: {slide.title}")
    if slide.body:
        parts.append("Body:\n" + slide.body)
    if slide.notes:
        parts.append("Notes:\n" + slide.notes)
    for i, table in enumerate(slide.tables, start=1):
        parts.append(f"Table {i}:\n" + _table_to_md(table))
    return "\n".join(parts)


def page_to_text(page: PageData) -> str:
    """Render one PDF page to a plain-text block for the normalize prompt."""
    parts = [f"[Page {page.number}]"]
    if page.text:
        parts.append(page.text)
    for i, table in enumerate(page.tables, start=1):
        parts.append(f"Table {i}:\n" + _table_to_md(table))
    return "\n".join(parts)


def _table_to_md(table: list[list[str]]) -> str:
    """Render a table (list of string rows) as a GitHub-flavored markdown table."""
    if not table:
        return ""
    header = table[0]
    lines = ["| " + " | ".join(header) + " |"]
    lines.append("| " + " | ".join("---" for _ in header) + " |")
    for row in table[1:]:
        # Pad/truncate row to header width for a valid table.
        cells = list(row) + [""] * (len(header) - len(row))
        lines.append("| " + " | ".join(cells[: len(header)]) + " |")
    return "\n".join(lines)


def chunk_units(unit_texts: Sequence[str], chunk_tokens: int) -> list[list[str]]:
    """Group unit texts into chunks each under ``chunk_tokens`` estimated tokens.

    Units are never split; a single oversized unit becomes its own chunk.

    Args:
        unit_texts: Per-slide/per-page text blocks.
        chunk_tokens: Token budget per chunk.

    Returns:
        A list of chunks, each a list of unit texts.
    """
    chunks: list[list[str]] = []
    current: list[str] = []
    current_tokens = 0
    for text in unit_texts:
        t = estimate_tokens(text)
        if current and current_tokens + t > chunk_tokens:
            chunks.append(current)
            current = []
            current_tokens = 0
        current.append(text)
        current_tokens += t
    if current:
        chunks.append(current)
    return chunks or [[]]


def _normalize(
    unit_texts: list[str],
    prompt_name: str,
    client: Any,
    config: LLMConfig,
    prompts: Optional[PromptLibrary],
    progress: ProgressCB,
    chunk_tokens: Optional[int],
) -> str:
    """Shared normalization driver used by ppt/report wrappers."""
    prompts = prompts or default_library()
    limit = chunk_tokens or min(
        DEFAULT_CHUNK_TOKENS, max(4_000, config.context_length - config.max_tokens - 2_000)
    )
    chunks = chunk_units(unit_texts, limit)
    _emit(progress, f"입력을 {len(chunks)}개 청크로 분할했습니다 (단위 {len(unit_texts)}개)")

    outputs: list[str] = []
    for idx, chunk in enumerate(chunks, start=1):
        _emit(progress, f"청크 {idx}/{len(chunks)} 정규화 중...")
        content = "\n\n".join(chunk)
        prompt = prompts.render(prompt_name, content=content)
        response = client.chat(
            prompt, temperature=config.temperature_normalize, max_tokens=config.max_tokens
        )
        outputs.append(response.text.strip())
    return "\n\n".join(o for o in outputs if o)


def normalize_ppt(
    slides: list[SlideData],
    client: Any,
    config: LLMConfig,
    prompts: Optional[PromptLibrary] = None,
    progress: ProgressCB = None,
    chunk_tokens: Optional[int] = None,
) -> str:
    """Normalize a presentation into slide-tagged markdown (``## Slide N``)."""
    unit_texts = [slide_to_text(s) for s in slides]
    return _normalize(
        unit_texts, "normalize_ppt", client, config, prompts, progress, chunk_tokens
    )


def normalize_report(
    pages: list[PageData],
    client: Any,
    config: LLMConfig,
    prompts: Optional[PromptLibrary] = None,
    progress: ProgressCB = None,
    chunk_tokens: Optional[int] = None,
) -> str:
    """Normalize a report PDF into heading-tagged markdown (``## 1.1`` + id)."""
    unit_texts = [page_to_text(p) for p in pages]
    return _normalize(
        unit_texts, "normalize_report", client, config, prompts, progress, chunk_tokens
    )


def _emit(progress: ProgressCB, message: str) -> None:
    """Send ``message`` to the progress callback if provided."""
    if progress is not None:
        progress(message)
