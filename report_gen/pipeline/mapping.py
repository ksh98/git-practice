"""Step 3 (last-year mapping) and Step 4 (this-year TOC design).

Both steps feed only compact *indexes* (ids + titles + topics) to the LLM -- not
the full documents -- and expect JSON back, which is parsed via
:meth:`LMStudioClient.chat_json` (fence stripping + retry on parse failure).
"""

from __future__ import annotations

import json
from typing import Any, Callable, Optional

from report_gen.utils.config import LLMConfig
from report_gen.utils.md_utils import build_ppt_index, build_report_index
from report_gen.utils.prompt_loader import PromptLibrary, default_library

ProgressCB = Optional[Callable[[str], None]]


def generate_mapping(
    last_ppt_md: str,
    last_report_md: str,
    client: Any,
    config: LLMConfig,
    prompts: Optional[PromptLibrary] = None,
    progress: ProgressCB = None,
) -> list[dict[str, Any]]:
    """Step 3: build the last-year PPT <-> report section mapping.

    Args:
        last_ppt_md: Normalized markdown of last year's presentation.
        last_report_md: Normalized markdown of last year's report.
        client: LLM client exposing ``chat_json``.
        config: LLM settings (uses the deterministic normalize temperature).
        prompts: Prompt library (defaults to packaged prompts).
        progress: Optional progress callback.

    Returns:
        A list of mapping records (see ``prompts/last_year_mapping.txt``).

    Raises:
        ValueError: If the model does not return a JSON array.
    """
    prompts = prompts or default_library()
    ppt_index = build_ppt_index(last_ppt_md)
    report_index = build_report_index(last_report_md)
    _emit(progress, "작년 PPT/보고서 인덱스로 매핑 요청 중...")

    prompt = prompts.render(
        "last_year_mapping", ppt_index=ppt_index, report_index=report_index
    )
    result = client.chat_json(prompt, temperature=config.temperature_normalize)
    # Accept either a bare list or an object wrapping a "mapping" list.
    if isinstance(result, dict):
        result = result.get("mapping") or result.get("mappings") or []
    if not isinstance(result, list):
        raise ValueError("매핑 결과가 JSON 배열이 아닙니다")
    _emit(progress, f"매핑 {len(result)}건 생성 완료")
    return result


def design_toc(
    last_report_md: str,
    mapping: list[dict[str, Any]],
    this_ppt_md: str,
    client: Any,
    config: LLMConfig,
    prompts: Optional[PromptLibrary] = None,
    progress: ProgressCB = None,
) -> dict[str, Any]:
    """Step 4: design this year's table of contents.

    Args:
        last_report_md: Normalized markdown of last year's report (for its TOC).
        mapping: The Step-3 mapping list.
        this_ppt_md: Normalized markdown of this year's presentation.
        client: LLM client exposing ``chat_json``.
        config: LLM settings.
        prompts: Prompt library.
        progress: Optional progress callback.

    Returns:
        A dict with a ``"toc"`` list (see ``prompts/design_toc.txt``).

    Raises:
        ValueError: If the result has no ``toc`` list.
    """
    prompts = prompts or default_library()
    last_toc = build_report_index(last_report_md)
    this_index = build_ppt_index(this_ppt_md)
    mapping_json = json.dumps(mapping, ensure_ascii=False, indent=2)
    _emit(progress, "작년 목차 + 매핑 + 올해 PPT로 목차 설계 요청 중...")

    prompt = prompts.render(
        "design_toc",
        last_toc=last_toc,
        mapping_json=mapping_json,
        this_ppt_index=this_index,
    )
    result = client.chat_json(prompt, temperature=config.temperature_normalize)
    if isinstance(result, list):
        result = {"toc": result}
    if not isinstance(result, dict) or "toc" not in result:
        raise ValueError("목차 결과에 'toc' 항목이 없습니다")
    _emit(progress, f"목차 설계 완료 (최상위 {len(result.get('toc', []))}개 절)")
    return result


def flatten_toc(toc: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten a TOC dict into an ordered list of leaf sections.

    A node with no ``children`` is a leaf (a section to generate).  Each returned
    record is augmented with a ``path`` (list of ancestor titles) for context.

    Args:
        toc: A dict shaped like ``{"toc": [ {id, title, children?}, ... ]}``.

    Returns:
        Ordered leaf sections.
    """
    leaves: list[dict[str, Any]] = []

    def walk(nodes: list[dict[str, Any]], path: list[str]) -> None:
        for node in nodes:
            title = node.get("title", "")
            children = node.get("children") or []
            if children:
                walk(children, path + [title])
            else:
                record = dict(node)
                record["path"] = path + [title]
                leaves.append(record)

    walk(toc.get("toc", []), [])
    return leaves


def _emit(progress: ProgressCB, message: str) -> None:
    """Send ``message`` to the progress callback if provided."""
    if progress is not None:
        progress(message)
