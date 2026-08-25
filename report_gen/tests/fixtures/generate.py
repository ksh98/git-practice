"""Build sample .pptx and .pdf fixtures programmatically.

Kept as code (not committed binaries) so fixtures are reproducible and diff-able,
per the spec: "테스트용 샘플 파일은 tests/fixtures/ 폴더에 python-pptx로
프로그래매틱하게 생성하는 코드로 준비".

PDF fixtures use ASCII text so text extraction is font-independent and reliable
across environments; the PPTX fixtures include Korean to exercise Hangul paths.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path


def make_sample_pptx(
    path: str | Path,
    titles: Sequence[str] | None = None,
    with_table: bool = True,
    with_notes: bool = True,
) -> Path:
    """Create a small presentation with titles, body, optional table and notes.

    Args:
        path: Output ``.pptx`` path.
        titles: Slide titles; defaults to a 4-slide Korean sample.
        with_table: Add a table to the last slide.
        with_notes: Add speaker notes to each slide.

    Returns:
        The output path.
    """
    from pptx import Presentation
    from pptx.util import Inches

    titles = list(titles or ["회사 개요", "시장 규모", "제품 로드맵", "재무 성과"])
    prs = Presentation()
    title_body_layout = prs.slide_layouts[1]  # "Title and Content"

    for i, title in enumerate(titles, start=1):
        slide = prs.slides.add_slide(title_body_layout)
        slide.shapes.title.text = title
        body = slide.placeholders[1]
        body.text = f"{title}에 대한 본문 요점 1"
        body.text_frame.add_paragraph().text = f"{title}에 대한 본문 요점 2 (슬라이드 {i})"
        if with_notes:
            slide.notes_slide.notes_text_frame.text = f"{title} 발표자 노트 {i}"

    if with_table:
        slide = prs.slides[-1]
        rows, cols = 3, 2
        left, top, width, height = Inches(1), Inches(4), Inches(6), Inches(1.5)
        table = slide.shapes.add_table(rows, cols, left, top, width, height).table
        table.cell(0, 0).text = "항목"
        table.cell(0, 1).text = "값"
        table.cell(1, 0).text = "매출"
        table.cell(1, 1).text = "120억"
        table.cell(2, 0).text = "성장률"
        table.cell(2, 1).text = "20%"

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(path))
    return path


def make_sample_pdf(
    path: str | Path,
    pages: Sequence[Sequence[str]] | None = None,
) -> Path:
    """Create a small PDF where each page holds several lines of ASCII text.

    Args:
        path: Output ``.pdf`` path.
        pages: A sequence of pages, each a sequence of text lines. Defaults to a
            3-page sample.

    Returns:
        The output path.
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    pages = list(
        pages
        or [
            [
                "Section 1. Overview",
                "This is page one of the sample report.",
                "Market summary and background.",
            ],
            [
                "Section 2. Market Size",
                "Revenue was 100 in 2024.",
                "Growth trend continues into the year.",
            ],
            [
                "Section 3. Roadmap",
                "Product plans for the next period.",
                "Key milestones are listed here.",
            ],
        ]
    )
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)
    _, height = A4
    for page_lines in pages:
        y = height - 72
        for line in page_lines:
            c.drawString(72, y, line)
            y -= 24
        c.showPage()
    c.save()
    return path
