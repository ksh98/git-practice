"""Tests for Step-2 normalization chunking + merge (mock LLM)."""

from __future__ import annotations

from report_gen.pipeline import normalize
from report_gen.pipeline.parsers import PageData, SlideData
from report_gen.tests.fakes import ChunkRecordingLLM
from report_gen.utils.config import LLMConfig


def _slides(n: int) -> list[SlideData]:
    return [
        SlideData(number=i, title=f"제목 {i}", body="본문 " * 50, notes="노트")
        for i in range(1, n + 1)
    ]


def test_chunk_units_splits_on_boundaries():
    texts = ["a" * 100, "b" * 100, "c" * 100]  # ~40 tokens each
    chunks = normalize.chunk_units(texts, chunk_tokens=50)  # ~1 unit per chunk
    assert len(chunks) == 3
    # Every unit ends up in exactly one chunk.
    flat = [t for c in chunks for t in c]
    assert flat == texts


def test_chunk_units_groups_when_budget_allows():
    texts = ["a" * 10, "b" * 10, "c" * 10]
    chunks = normalize.chunk_units(texts, chunk_tokens=10_000)
    assert len(chunks) == 1


def test_normalize_ppt_multiple_chunks_preserve_headings():
    """A long deck is split into several LLM calls and merged with all ids."""
    slides = _slides(6)
    client = ChunkRecordingLLM()
    cfg = LLMConfig()

    md = normalize.normalize_ppt(slides, client, cfg, chunk_tokens=400)

    # One chat call per chunk; more than one chunk was needed.
    assert len(client.calls) > 1
    # Heading hierarchy preserved across chunk boundaries: every slide -> heading.
    for i in range(1, 7):
        assert f"## Section {i}" in md
        assert f"<!-- id: S{i} -->" in md


def test_normalize_report_single_chunk():
    pages = [PageData(number=i, text="짧은 텍스트") for i in range(1, 3)]
    client = ChunkRecordingLLM()
    cfg = LLMConfig()

    md = normalize.normalize_report(pages, client, cfg, chunk_tokens=10_000)
    assert len(client.calls) == 1
    assert "## Section 1" in md
