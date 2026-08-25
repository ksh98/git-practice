"""Step 7: integrate drafts into a final report and convert to DOCX.

Order of operations:

1. Merge ``drafts/*.md`` in TOC order.
2. Generate 요약 / 서론 / 결론 (executive summary, intro, conclusion) using last
   year's report as a style reference.
3. Run a tone/terminology-unification pass (content unchanged, notation only),
   falling back to per-section unification if the whole document overflows the
   context window.
4. Write ``output/final_report.md``.
5. Convert to ``output/final_report.docx`` via pypandoc / system pandoc,
   optionally using a reference DOCX for style inheritance.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable, Optional

from report_gen.pipeline.llm_client import ContextOverflowError
from report_gen.pipeline.mapping import flatten_toc
from report_gen.utils.config import LLMConfig
from report_gen.utils.prompt_loader import PromptLibrary, default_library
from report_gen.utils.workspace import Workspace

ProgressCB = Optional[Callable[[str], None]]

_DELIM_SUMMARY = "===요약==="
_DELIM_INTRO = "===서론==="
_DELIM_CONCLUSION = "===결론==="
_STYLE_REF_MAX_CHARS = 6000


def merge_drafts(toc: dict[str, Any], workspace: Workspace) -> str:
    """Concatenate existing drafts in TOC (leaf) order."""
    parts: list[str] = []
    for section in flatten_toc(toc):
        sid = section.get("id", "")
        path = workspace.draft_path(sid)
        if path.exists():
            parts.append(path.read_text(encoding="utf-8").strip())
    return "\n\n".join(p for p in parts if p)


def generate_front_back_matter(
    body_md: str,
    last_report_md: str,
    client: Any,
    config: LLMConfig,
    prompts: Optional[PromptLibrary] = None,
) -> dict[str, str]:
    """Generate 요약/서론/결론 and return them as a dict.

    Returns:
        Dict with keys ``summary``, ``intro``, ``conclusion``.
    """
    prompts = prompts or default_library()
    style_ref = last_report_md[:_STYLE_REF_MAX_CHARS]
    prompt = prompts.render(
        "intro_conclusion", body=body_md, style_reference=style_ref
    )
    text = client.chat(prompt, temperature=config.temperature).text
    return _split_front_back(text)


def _split_front_back(text: str) -> dict[str, str]:
    """Split delimiter-separated intro/conclusion output into parts."""
    result = {"summary": "", "intro": "", "conclusion": ""}
    if _DELIM_SUMMARY in text or _DELIM_INTRO in text or _DELIM_CONCLUSION in text:
        # Parse by delimiters in any order.
        segments = _segment(text)
        result.update(segments)
    else:
        result["intro"] = text.strip()
    return result


def _segment(text: str) -> dict[str, str]:
    """Return {summary,intro,conclusion} extracted by their delimiters."""
    markers = [
        (_DELIM_SUMMARY, "summary"),
        (_DELIM_INTRO, "intro"),
        (_DELIM_CONCLUSION, "conclusion"),
    ]
    # Find positions of each present marker.
    positions = []
    for marker, key in markers:
        idx = text.find(marker)
        if idx != -1:
            positions.append((idx, marker, key))
    positions.sort()
    out: dict[str, str] = {}
    for i, (idx, marker, key) in enumerate(positions):
        start = idx + len(marker)
        end = positions[i + 1][0] if i + 1 < len(positions) else len(text)
        out[key] = text[start:end].strip()
    return out


def unify_tone(
    body_md: str,
    client: Any,
    config: LLMConfig,
    prompts: Optional[PromptLibrary] = None,
    progress: ProgressCB = None,
) -> str:
    """Run the tone/terminology-unification pass on ``body_md``.

    Falls back to per-section unification (split on top-level ``#``/``##``
    headings) if the whole body overflows the context window.
    """
    prompts = prompts or default_library()
    try:
        prompt = prompts.render("style_unify", body=body_md)
        return client.chat(prompt, temperature=config.temperature_unify).text.strip()
    except ContextOverflowError:
        _emit(progress, "본문이 커서 섹션 단위로 톤 통일을 수행합니다")
        chunks = _split_on_headings(body_md)
        unified = []
        for chunk in chunks:
            prompt = prompts.render("style_unify", body=chunk)
            unified.append(
                client.chat(prompt, temperature=config.temperature_unify).text.strip()
            )
        return "\n\n".join(unified)


def _split_on_headings(md: str) -> list[str]:
    """Split markdown into chunks starting at each top-level heading."""
    lines = md.splitlines()
    starts = [i for i, ln in enumerate(lines) if ln.startswith("#")]
    if not starts:
        return [md]
    chunks = []
    for idx, start in enumerate(starts):
        end = starts[idx + 1] if idx + 1 < len(starts) else len(lines)
        chunks.append("\n".join(lines[start:end]).strip())
    return chunks


def assemble_final(
    project_name: str, front_back: dict[str, str], body_md: str
) -> str:
    """Assemble the final markdown document (title, 요약, 서론, body, 결론)."""
    parts = [f"# {project_name}"]
    if front_back.get("summary"):
        parts.append("## 요약\n\n" + front_back["summary"])
    if front_back.get("intro"):
        parts.append("## 서론\n\n" + front_back["intro"])
    parts.append(body_md)
    if front_back.get("conclusion"):
        parts.append("## 결론\n\n" + front_back["conclusion"])
    return "\n\n".join(parts).strip() + "\n"


def convert_to_docx(
    md_path: str | Path,
    docx_path: str | Path,
    reference_docx: Optional[str | Path] = None,
    logger: Optional[Any] = None,
) -> Optional[Path]:
    """Convert a markdown file to DOCX using pypandoc or system pandoc.

    Args:
        md_path: Source markdown.
        docx_path: Target DOCX.
        reference_docx: Optional DOCX passed as pandoc ``--reference-doc``.
        logger: Optional logger.

    Returns:
        The DOCX path on success, or ``None`` if no pandoc is available (the
        markdown is still produced; the user can convert manually).
    """
    md_path = Path(md_path)
    docx_path = Path(docx_path)
    docx_path.parent.mkdir(parents=True, exist_ok=True)
    extra_args: list[str] = []
    if reference_docx and Path(reference_docx).exists():
        extra_args += ["--reference-doc", str(reference_docx)]

    # 1) pypandoc.
    try:
        import pypandoc  # type: ignore

        pypandoc.convert_file(
            str(md_path),
            "docx",
            outputfile=str(docx_path),
            extra_args=extra_args,
        )
        _log(logger, "info", f"pypandoc로 DOCX 생성: {docx_path}")
        return docx_path
    except Exception as exc:  # noqa: BLE001 - fall through to system pandoc
        _log(logger, "debug", f"pypandoc 사용 불가: {exc}")

    # 2) System pandoc.
    pandoc = shutil.which("pandoc")
    if pandoc:
        cmd = [pandoc, str(md_path), "-o", str(docx_path)] + extra_args
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=120)
            _log(logger, "info", f"pandoc로 DOCX 생성: {docx_path}")
            return docx_path
        except Exception as exc:  # noqa: BLE001
            _log(logger, "warning", f"pandoc 변환 실패: {exc}")

    _log(
        logger,
        "warning",
        "pandoc가 설치되어 있지 않아 DOCX 변환을 건너뜁니다. "
        "final_report.md를 한컴/워드에서 직접 변환하세요.",
    )
    return None


def integrate(
    toc: dict[str, Any],
    last_report_md: str,
    client: Any,
    config: LLMConfig,
    workspace: Workspace,
    prompts: Optional[PromptLibrary] = None,
    progress: ProgressCB = None,
    reference_docx: Optional[str | Path] = None,
    logger: Optional[Any] = None,
) -> dict[str, Optional[Path]]:
    """Run the full Step-7 integration and return output paths.

    Returns:
        Dict with ``final_md`` (always) and ``final_docx`` (may be ``None``).
    """
    prompts = prompts or default_library()
    workspace.output_dir.mkdir(parents=True, exist_ok=True)

    _emit(progress, "초안 병합 중...")
    body = merge_drafts(toc, workspace)

    _emit(progress, "서론·결론·요약 생성 중...")
    front_back = generate_front_back_matter(body, last_report_md, client, config, prompts)

    _emit(progress, "톤·용어 통일 중...")
    body = unify_tone(body, client, config, prompts, progress)

    final_md_text = assemble_final(workspace.project_name, front_back, body)
    workspace.final_md.write_text(final_md_text, encoding="utf-8")
    _emit(progress, f"final_report.md 저장: {workspace.final_md}")

    _emit(progress, "DOCX 변환 중...")
    docx = convert_to_docx(
        workspace.final_md, workspace.final_docx, reference_docx, logger
    )
    if docx:
        _emit(progress, f"final_report.docx 저장: {docx}")
    else:
        _emit(progress, "DOCX 변환은 건너뜀 (pandoc 미설치)")
    return {"final_md": workspace.final_md, "final_docx": docx}


def _emit(progress: ProgressCB, message: str) -> None:
    """Send ``message`` to the progress callback if provided."""
    if progress is not None:
        progress(message)


def _log(logger: Optional[Any], level: str, message: str) -> None:
    """Emit ``message`` to ``logger`` if provided."""
    if logger is not None:
        getattr(logger, level, logger.info)(message)
