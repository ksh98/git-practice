"""Tests for Step-1 parsers (PPTX and PDF)."""

from __future__ import annotations

from report_gen.pipeline import parsers
from report_gen.tests.fixtures.generate import make_sample_pdf, make_sample_pptx


def test_parse_pptx_slide_count_and_titles(tmp_path):
    """A generated deck yields the expected slide count and titles."""
    pptx_path = make_sample_pptx(
        tmp_path / "deck.pptx",
        titles=["회사 개요", "시장 규모", "제품 로드맵"],
    )
    slides = parsers.parse_pptx(pptx_path)

    assert len(slides) == 3
    assert [s.title for s in slides] == ["회사 개요", "시장 규모", "제품 로드맵"]
    # Body and notes are captured.
    assert "본문 요점" in slides[0].body
    assert slides[0].notes.startswith("회사 개요 발표자 노트")


def test_parse_pptx_extracts_table(tmp_path):
    """A table on a slide is extracted as rows of strings."""
    pptx_path = make_sample_pptx(tmp_path / "deck.pptx", with_table=True)
    slides = parsers.parse_pptx(pptx_path)

    tables = [t for s in slides for t in s.tables]
    assert tables, "expected at least one table"
    header = tables[0][0]
    assert header == ["항목", "값"]
    # The 'value' column contains the revenue figure.
    flat = [cell for row in tables[0] for cell in row]
    assert "120억" in flat


def test_parse_pdf_text(tmp_path):
    """PDF page text is extracted per page."""
    pdf_path = make_sample_pdf(
        tmp_path / "report.pdf",
        pages=[
            ["Section 1 Overview", "First page body line."],
            ["Section 2 Details", "Second page body line."],
        ],
    )
    pages = parsers.parse_pdf(pdf_path)

    assert len(pages) == 2
    assert "Overview" in pages[0].text
    assert "Second page body line." in pages[1].text


def test_parse_report_input_copies_pdf(tmp_path):
    """A .pdf report input is copied to the destination and parsed."""
    src = make_sample_pdf(tmp_path / "src.pdf")
    dest = tmp_path / "input" / "last_report.pdf"
    pages = parsers.parse_report_input(src, dest)

    assert dest.exists()
    assert len(pages) == 3
