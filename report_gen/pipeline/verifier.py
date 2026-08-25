"""Step 6: self-verification of each section draft.

The same model checks each draft for hallucinations, style drift, year
confusion, duplication, and unsupported claims.  The verification prompt asks
the model to begin its output with an ``<!-- issues: N -->`` marker so the GUI
can show a per-section summary (문제 없음 / N개 이슈).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from report_gen.pipeline.mapping import flatten_toc
from report_gen.utils.config import LLMConfig
from report_gen.utils.prompt_loader import PromptLibrary, default_library
from report_gen.utils.workspace import Workspace

ProgressCB = Callable[[str], None] | None
_ISSUES_RE = re.compile(r"<!--\s*issues:\s*(\d+)\s*-->")


def parse_issue_count(verify_md: str) -> int:
    """Return the issue count from a verification result (``0`` if none found)."""
    m = _ISSUES_RE.search(verify_md or "")
    return int(m.group(1)) if m else 0


def verify_section(
    section_id: str,
    section_title: str,
    draft_md: str,
    client: Any,
    config: LLMConfig,
    prompts: PromptLibrary | None = None,
) -> tuple[str, int]:
    """Verify one draft; return the verification markdown and issue count."""
    prompts = prompts or default_library()
    prompt = prompts.render(
        "verify_section",
        section_id=section_id,
        section_title=section_title,
        draft=draft_md,
    )
    response = client.chat(prompt, temperature=config.temperature_verify)
    text = response.text.strip()
    return text, parse_issue_count(text)


def verify_all(
    toc: dict[str, Any],
    client: Any,
    config: LLMConfig,
    workspace: Workspace,
    prompts: PromptLibrary | None = None,
    progress: ProgressCB = None,
    only_ids: list[str] | None = None,
) -> dict[str, int]:
    """Verify every section that has a draft; write ``verify/{id}.md`` files.

    Returns:
        Mapping of section id -> issue count.
    """
    prompts = prompts or default_library()
    workspace.verify_dir.mkdir(parents=True, exist_ok=True)
    leaves = flatten_toc(toc)
    if only_ids is not None:
        wanted = set(only_ids)
        leaves = [s for s in leaves if s.get("id") in wanted]

    results: dict[str, int] = {}
    total = len(leaves)
    for idx, section in enumerate(leaves, start=1):
        sid = section.get("id", f"S{idx}")
        draft_path = workspace.draft_path(sid)
        if not draft_path.exists():
            _emit(progress, f"[{idx}/{total}] {sid} 초안 없음 -> 검증 건너뜀")
            continue
        _emit(progress, f"[{idx}/{total}] {sid} 검증 중...")
        draft_md = draft_path.read_text(encoding="utf-8")
        text, count = verify_section(
            sid, section.get("title", ""), draft_md, client, config, prompts
        )
        workspace.verify_path(sid).write_text(text, encoding="utf-8")
        results[sid] = count
    n_issues = sum(1 for c in results.values() if c > 0)
    _emit(progress, f"검증 완료: {len(results)}개 섹션 중 {n_issues}개 섹션에 이슈")
    return results


def _emit(progress: ProgressCB, message: str) -> None:
    """Send ``message`` to the progress callback if provided."""
    if progress is not None:
        progress(message)
