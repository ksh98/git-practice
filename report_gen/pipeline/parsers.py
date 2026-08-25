"""Step 1 parsing: PPTX, PDF, and HWP -> PDF conversion + extraction.

* PPTX is parsed with ``python-pptx`` (slide title/body/notes/tables).
* PDF is parsed with ``pdfplumber`` (page text + tables).
* HWP/HWPX is first converted to PDF, trying (in order):
    1. Hancom Office COM automation (Windows, ``pywin32``) -- highest fidelity,
    2. LibreOffice headless (``soffice --headless --convert-to pdf``),
  and, if both are unavailable, raising :class:`HwpConversionError` so the GUI
  can ask the user to convert manually.

Only ``python-pptx`` and ``pdfplumber`` are imported at module load; the
Windows-only ``win32com`` import happens lazily inside the converter.
"""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional


class ParseError(RuntimeError):
    """Raised when a source document cannot be parsed."""


class HwpConversionError(RuntimeError):
    """Raised when an .hwp/.hwpx file cannot be converted to PDF automatically."""


@dataclass
class SlideData:
    """Structured content of a single slide."""

    number: int
    title: str = ""
    body: str = ""
    notes: str = ""
    tables: list[list[list[str]]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PageData:
    """Structured content of a single PDF page."""

    number: int
    text: str = ""
    tables: list[list[list[str]]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# -- PPTX -------------------------------------------------------------------
def parse_pptx(path: str | Path) -> list[SlideData]:
    """Parse a ``.pptx`` file into a list of :class:`SlideData`.

    Args:
        path: Path to the presentation.

    Returns:
        One :class:`SlideData` per slide, in slide order.

    Raises:
        ParseError: If the file cannot be opened as a presentation.
    """
    try:
        from pptx import Presentation
    except ImportError as exc:  # pragma: no cover - env dependent
        raise ParseError("python-pptx is required to parse .pptx files") from exc

    path = Path(path)
    try:
        prs = Presentation(str(path))
    except Exception as exc:  # noqa: BLE001
        raise ParseError(f"PPTX 열기 실패: {path} ({exc})") from exc

    slides: list[SlideData] = []
    for idx, slide in enumerate(prs.slides, start=1):
        title = ""
        body_parts: list[str] = []
        tables: list[list[list[str]]] = []

        title_shape = None
        try:
            title_shape = slide.shapes.title
        except (AttributeError, ValueError):
            title_shape = None
        if title_shape is not None and title_shape.has_text_frame:
            title = title_shape.text_frame.text.strip()

        for shape in slide.shapes:
            if shape is title_shape:
                continue
            if shape.has_table:
                tables.append(_read_table(shape.table))
                continue
            if shape.has_text_frame:
                text = shape.text_frame.text.strip()
                if text:
                    body_parts.append(text)

        notes = ""
        if slide.has_notes_slide:
            notes_tf = slide.notes_slide.notes_text_frame
            if notes_tf is not None:
                notes = notes_tf.text.strip()

        slides.append(
            SlideData(
                number=idx,
                title=title,
                body="\n".join(body_parts).strip(),
                notes=notes,
                tables=tables,
            )
        )
    return slides


def _read_table(table: Any) -> list[list[str]]:
    """Read a python-pptx table into a list of string rows."""
    rows: list[list[str]] = []
    for row in table.rows:
        rows.append([cell.text.strip() for cell in row.cells])
    return rows


# -- PDF --------------------------------------------------------------------
def parse_pdf(path: str | Path) -> list[PageData]:
    """Parse a ``.pdf`` file into a list of :class:`PageData`.

    Args:
        path: Path to the PDF.

    Returns:
        One :class:`PageData` per page, in page order.

    Raises:
        ParseError: If the file cannot be opened.
    """
    try:
        import pdfplumber
    except ImportError as exc:  # pragma: no cover - env dependent
        raise ParseError("pdfplumber is required to parse .pdf files") from exc

    path = Path(path)
    pages: list[PageData] = []
    try:
        with pdfplumber.open(str(path)) as pdf:
            for idx, page in enumerate(pdf.pages, start=1):
                text = page.extract_text() or ""
                raw_tables = page.extract_tables() or []
                tables = [
                    [[("" if c is None else str(c)) for c in row] for row in tbl]
                    for tbl in raw_tables
                ]
                pages.append(PageData(number=idx, text=text.strip(), tables=tables))
    except ParseError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ParseError(f"PDF 열기 실패: {path} ({exc})") from exc
    return pages


# -- HWP --------------------------------------------------------------------
def convert_hwp_to_pdf(
    src: str | Path,
    dest_pdf: str | Path,
    logger: Optional[Any] = None,
) -> Path:
    """Convert an ``.hwp``/``.hwpx`` file to PDF.

    Tries Hancom COM automation first (Windows only), then LibreOffice headless.

    Args:
        src: Source .hwp/.hwpx path.
        dest_pdf: Desired output PDF path.
        logger: Optional logger.

    Returns:
        Path to the created PDF.

    Raises:
        HwpConversionError: If no automatic converter is available/succeeds.
    """
    src = Path(src)
    dest_pdf = Path(dest_pdf)
    dest_pdf.parent.mkdir(parents=True, exist_ok=True)

    errors: list[str] = []

    # 1) Hancom Office COM (Windows).
    if platform.system() == "Windows":
        try:
            return _convert_with_hancom(src, dest_pdf, logger)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"Hancom COM: {exc}")
            _log(logger, "warning", f"한컴오피스 자동화 실패: {exc}")

    # 2) LibreOffice headless.
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        try:
            return _convert_with_libreoffice(soffice, src, dest_pdf, logger)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"LibreOffice: {exc}")
            _log(logger, "warning", f"LibreOffice 변환 실패: {exc}")
    else:
        errors.append("LibreOffice(soffice) 실행 파일을 찾을 수 없음")

    raise HwpConversionError(
        "HWP -> PDF 자동 변환에 실패했습니다. 한컴오피스에서 직접 PDF로 저장한 뒤 "
        "해당 PDF를 다시 선택해 주세요. 상세: " + " | ".join(errors)
    )


def _convert_with_hancom(src: Path, dest_pdf: Path, logger: Optional[Any]) -> Path:
    """Convert using the Hancom Office ``HwpObject`` COM interface."""
    import win32com.client  # type: ignore  # lazy, Windows-only

    hwp = win32com.client.gencache.EnsureDispatch("HWPFrame.HwpObject")
    try:
        # Reduce security prompts for automated conversion.
        hwp.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule")
    except Exception:  # noqa: BLE001 - module may be unavailable
        pass
    hwp.Open(str(src))
    hwp.SaveAs(str(dest_pdf), "PDF")
    hwp.Quit()
    _log(logger, "info", f"한컴오피스로 PDF 변환 완료: {dest_pdf}")
    if not dest_pdf.exists():
        raise HwpConversionError("Hancom 변환 후 PDF가 생성되지 않았습니다")
    return dest_pdf


def _convert_with_libreoffice(
    soffice: str, src: Path, dest_pdf: Path, logger: Optional[Any]
) -> Path:
    """Convert using ``soffice --headless --convert-to pdf``."""
    out_dir = dest_pdf.parent
    cmd = [
        soffice,
        "--headless",
        "--convert-to",
        "pdf",
        "--outdir",
        str(out_dir),
        str(src),
    ]
    _log(logger, "info", f"LibreOffice 변환 실행: {' '.join(cmd)}")
    subprocess.run(cmd, check=True, capture_output=True, timeout=300)
    produced = out_dir / (src.stem + ".pdf")
    if produced != dest_pdf and produced.exists():
        shutil.move(str(produced), str(dest_pdf))
    if not dest_pdf.exists():
        raise HwpConversionError("LibreOffice 변환 후 PDF가 생성되지 않았습니다")
    _log(logger, "info", f"LibreOffice로 PDF 변환 완료: {dest_pdf}")
    return dest_pdf


def parse_report_input(
    src: str | Path,
    dest_pdf: str | Path,
    logger: Optional[Any] = None,
) -> list[PageData]:
    """Parse a report input that may be .pdf, .hwp, or .hwpx.

    A ``.pdf`` is parsed directly.  An ``.hwp``/``.hwpx`` is converted to
    ``dest_pdf`` first (see :func:`convert_hwp_to_pdf`).

    Args:
        src: Source report path.
        dest_pdf: Where a converted PDF should be written (also used as the
            copy target when ``src`` is already a PDF).
        logger: Optional logger.

    Returns:
        Parsed pages.

    Raises:
        HwpConversionError: If conversion is required but fails.
        ParseError: If the resulting/actual PDF cannot be parsed.
    """
    src = Path(src)
    dest_pdf = Path(dest_pdf)
    suffix = src.suffix.lower()
    if suffix == ".pdf":
        if src.resolve() != dest_pdf.resolve():
            dest_pdf.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest_pdf)
        pdf_path = dest_pdf
    elif suffix in (".hwp", ".hwpx"):
        pdf_path = convert_hwp_to_pdf(src, dest_pdf, logger=logger)
    else:
        raise ParseError(f"지원하지 않는 보고서 형식입니다: {suffix}")
    return parse_pdf(pdf_path)


# -- serialization ----------------------------------------------------------
def slides_to_dicts(slides: list[SlideData]) -> list[dict[str, Any]]:
    """Convert slides to plain dicts for JSON storage."""
    return [s.to_dict() for s in slides]


def pages_to_dicts(pages: list[PageData]) -> list[dict[str, Any]]:
    """Convert pages to plain dicts for JSON storage."""
    return [p.to_dict() for p in pages]


def dump_json(obj: Any, path: str | Path) -> Path:
    """Write ``obj`` to ``path`` as UTF-8 JSON and return the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _log(logger: Optional[Any], level: str, message: str) -> None:
    """Emit ``message`` to ``logger`` if provided."""
    if logger is not None:
        getattr(logger, level, logger.info)(message)
