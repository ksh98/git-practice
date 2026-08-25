"""Small helpers for the structured markdown produced in Step 2.

The normalize step emits markdown where each heading (report) or slide (PPT) is
tagged with an id comment, e.g.::

    ## 1.1 시장 규모
    <!-- id: S1.1 -->
    ...body...

    ## Slide 3: 개요
    <!-- id: SL-3 -->
    <!-- topic: ... --> <!-- keywords: ... -->
    ...body...

These helpers let later steps pull a single section/slide back out by id and
build compact indexes for the mapping/TOC prompts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_ID_RE = re.compile(r"<!--\s*id:\s*([^\s]+?)\s*-->")
_TOPIC_RE = re.compile(r"<!--\s*topic:\s*(.*?)\s*-->")
_KEYWORDS_RE = re.compile(r"<!--\s*keywords:\s*(.*?)\s*-->")


@dataclass
class Block:
    """One heading-delimited block of markdown.

    Attributes:
        level: Heading level (number of ``#``).
        title: Heading text (without leading ``#``).
        block_id: Value of the ``<!-- id: ... -->`` marker, or ``""``.
        body: Full block text including the heading line.
        topic: Value of a ``<!-- topic: ... -->`` marker if present.
        keywords: Value of a ``<!-- keywords: ... -->`` marker if present.
    """

    level: int
    title: str
    block_id: str
    body: str
    topic: str = ""
    keywords: str = ""


def iter_blocks(md: str) -> list[Block]:
    """Split ``md`` into heading-delimited :class:`Block` objects.

    A block starts at a heading line and runs until the next heading line (any
    level).  Content before the first heading is ignored.
    """
    lines = md.splitlines()
    # Indices of heading lines.
    starts = [i for i, ln in enumerate(lines) if _HEADING_RE.match(ln)]
    blocks: list[Block] = []
    for idx, start in enumerate(starts):
        end = starts[idx + 1] if idx + 1 < len(starts) else len(lines)
        chunk_lines = lines[start:end]
        body = "\n".join(chunk_lines).strip("\n")
        m = _HEADING_RE.match(lines[start])
        assert m is not None
        level = len(m.group(1))
        title = m.group(2).strip()
        block_id = _first(_ID_RE, body)
        blocks.append(
            Block(
                level=level,
                title=title,
                block_id=block_id,
                body=body,
                topic=_first(_TOPIC_RE, body),
                keywords=_first(_KEYWORDS_RE, body),
            )
        )
    return blocks


def extract_block_by_id(md: str, block_id: str) -> str:
    """Return the body of the block whose id equals ``block_id`` (or ``""``)."""
    for block in iter_blocks(md):
        if block.block_id == block_id:
            return block.body
    return ""


def extract_blocks_by_ids(md: str, block_ids: list[str]) -> str:
    """Return the concatenated bodies of every block whose id is in ``block_ids``.

    Blocks are returned in document order, and missing ids are silently skipped.
    """
    wanted = set(block_ids or [])
    if not wanted:
        return ""
    parts = [b.body for b in iter_blocks(md) if b.block_id in wanted]
    return "\n\n".join(parts)


def build_report_index(md: str) -> str:
    r"""Return a compact index of report headings for the mapping prompt.

    Each line is ``<id>\t<indent by level>title``.
    """
    lines = []
    for block in iter_blocks(md):
        if not block.block_id:
            continue
        indent = "  " * max(0, block.level - 1)
        lines.append(f"{block.block_id}\t{indent}{block.title}")
    return "\n".join(lines)


def build_ppt_index(md: str) -> str:
    """Return a compact slide index (id, title, topic/keywords) for prompts."""
    lines = []
    for block in iter_blocks(md):
        if not block.block_id:
            continue
        extra = ""
        if block.topic:
            extra += f" | topic: {block.topic}"
        if block.keywords:
            extra += f" | keywords: {block.keywords}"
        lines.append(f"{block.block_id}\t{block.title}{extra}")
    return "\n".join(lines)


def strip_code_fences(text: str) -> str:
    """Remove a surrounding ```lang ... ``` fence if the whole string is fenced."""
    stripped = text.strip()
    fence = re.match(r"^```[a-zA-Z0-9_-]*\n(.*)\n```$", stripped, re.DOTALL)
    if fence:
        return fence.group(1)
    return text


def _first(pattern: re.Pattern[str], text: str) -> str:
    """Return the first capture group of ``pattern`` in ``text`` or ``""``."""
    m = pattern.search(text)
    return m.group(1).strip() if m else ""
