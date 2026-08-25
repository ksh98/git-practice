"""Step 5: generate a draft for each section of the confirmed TOC.

For every leaf section the generator assembles three references -- last year's
related slides (A), last year's corresponding report section (B, the *style*
reference), and this year's related slides (C, the *fact* source) -- and asks
the LLM to write the section while inheriting B's style and stating only C's
facts.  Drafts are written to ``drafts/{section_id}.md`` so Step 5 can be
resumed or re-run section by section.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from report_gen.pipeline.mapping import flatten_toc
from report_gen.utils.config import LLMConfig
from report_gen.utils.md_utils import extract_block_by_id, extract_blocks_by_ids
from report_gen.utils.prompt_loader import PromptLibrary, default_library
from report_gen.utils.workspace import Workspace

ProgressCB = Callable[[str], None] | None
_NONE = "(해당 자료 없음)"


def last_year_slides_for(report_section_id: str, mapping: list[dict[str, Any]]) -> list[str]:
    """Return last-year slide ids mapped to ``report_section_id``."""
    slide_ids: list[str] = []
    for rec in mapping:
        if rec.get("report_section_id") == report_section_id:
            slide_ids.extend(rec.get("source_slide_ids") or [])
    return slide_ids


def build_section_references(
    section: dict[str, Any],
    mapping: list[dict[str, Any]],
    last_ppt_md: str,
    last_report_md: str,
    this_ppt_md: str,
) -> dict[str, str]:
    """Assemble references A/B/C for one section.

    Returns:
        Dict with keys ``ref_last_ppt``, ``ref_last_report``, ``ref_this_ppt``.
    """
    last_ref_id = section.get("last_year_reference") or ""
    this_slide_ids = section.get("source_this_year_slides") or []
    last_slide_ids = last_year_slides_for(last_ref_id, mapping) if last_ref_id else []

    ref_last_ppt = extract_blocks_by_ids(last_ppt_md, last_slide_ids) or _NONE
    ref_last_report = (
        extract_block_by_id(last_report_md, last_ref_id) if last_ref_id else ""
    ) or _NONE
    ref_this_ppt = extract_blocks_by_ids(this_ppt_md, this_slide_ids) or _NONE
    return {
        "ref_last_ppt": ref_last_ppt,
        "ref_last_report": ref_last_report,
        "ref_this_ppt": ref_this_ppt,
    }


def generate_section(
    section: dict[str, Any],
    mapping: list[dict[str, Any]],
    last_ppt_md: str,
    last_report_md: str,
    this_ppt_md: str,
    client: Any,
    config: LLMConfig,
    prompts: PromptLibrary | None = None,
) -> str:
    """Generate the markdown draft for a single section and return it."""
    prompts = prompts or default_library()
    refs = build_section_references(section, mapping, last_ppt_md, last_report_md, this_ppt_md)
    prompt = prompts.render(
        "generate_section",
        section_id=section.get("id", ""),
        section_title=section.get("title", ""),
        section_path=" > ".join(section.get("path", []) or [section.get("title", "")]),
        status=section.get("status", ""),
        note=section.get("note", "") or "",
        **refs,
    )
    response = client.chat(prompt, temperature=config.temperature, max_tokens=config.max_tokens)
    return response.text.strip()


def generate_all(
    toc: dict[str, Any],
    mapping: list[dict[str, Any]],
    last_ppt_md: str,
    last_report_md: str,
    this_ppt_md: str,
    client: Any,
    config: LLMConfig,
    workspace: Workspace,
    prompts: PromptLibrary | None = None,
    progress: ProgressCB = None,
    only_ids: list[str] | None = None,
    skip_existing: bool = False,
) -> list[str]:
    """Generate drafts for all (or a subset of) leaf sections.

    Args:
        toc: Confirmed TOC dict.
        mapping: Step-3 mapping list.
        last_ppt_md: Normalized markdown of last year's presentation.
        last_report_md: Normalized markdown of last year's report.
        this_ppt_md: Normalized markdown of this year's presentation.
        client: LLM client.
        config: LLM settings.
        workspace: Target workspace (drafts are written under ``drafts/``).
        prompts: Prompt library.
        progress: Optional progress callback.
        only_ids: When given, only regenerate these section ids.
        skip_existing: When ``True``, skip sections whose draft already exists
            (used for resume).

    Returns:
        The list of section ids that were (re)generated.
    """
    prompts = prompts or default_library()
    workspace.drafts_dir.mkdir(parents=True, exist_ok=True)
    leaves = flatten_toc(toc)
    if only_ids is not None:
        wanted = set(only_ids)
        leaves = [s for s in leaves if s.get("id") in wanted]

    generated: list[str] = []
    total = len(leaves)
    for idx, section in enumerate(leaves, start=1):
        sid = section.get("id", f"S{idx}")
        draft_path = workspace.draft_path(sid)
        if skip_existing and draft_path.exists():
            _emit(progress, f"[{idx}/{total}] {sid} 이미 존재 -> 건너뜀")
            continue
        _emit(progress, f"[{idx}/{total}] {sid} '{section.get('title', '')}' 생성 중...")
        draft = generate_section(
            section, mapping, last_ppt_md, last_report_md, this_ppt_md, client, config, prompts
        )
        draft_path.write_text(draft, encoding="utf-8")
        generated.append(sid)
    _emit(progress, f"{len(generated)}개 섹션 초안 생성 완료")
    return generated


def _emit(progress: ProgressCB, message: str) -> None:
    """Send ``message`` to the progress callback if provided."""
    if progress is not None:
        progress(message)
