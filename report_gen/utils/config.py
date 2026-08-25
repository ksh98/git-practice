"""Project configuration models and JSON persistence.

The configuration is intentionally split into an :class:`LLMConfig` (LM Studio /
OpenAI-compatible endpoint settings) and a :class:`ProjectConfig` (workspace and
input-file settings).  Everything is a plain dataclass so it round-trips cleanly
to ``config.json`` inside the workspace and stays free of any GUI dependency.

Design note (workflow principle): defaults follow the values discussed in the
project spec (base URL ``http://localhost:1234/v1``, model
``qwen2.5-32b-instruct``, generation temperature ``0.35`` and lower
temperatures for the more deterministic normalize/verify/unify steps).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

# Default endpoint / model values (kept here so the rest of the code never
# hard-codes URLs or model names -- see the "하드코딩 최소화" requirement).
DEFAULT_BASE_URL = "http://localhost:1234/v1"
DEFAULT_MODEL = "qwen2.5-32b-instruct"
DEFAULT_WORKSPACE_ROOT = "~/report_workspace"


@dataclass
class LLMConfig:
    """Settings for the LM Studio (OpenAI-compatible) endpoint.

    Attributes:
        base_url: OpenAI-compatible base URL, e.g. ``http://localhost:1234/v1``.
        api_key: Placeholder key; LM Studio ignores it but the SDK requires one.
        model: Model name as loaded in LM Studio.
        temperature: Default generation temperature (Step 5).
        temperature_normalize: Temperature for normalize step (Step 2).
        temperature_verify: Temperature for verification step (Step 6).
        temperature_unify: Temperature for tone-unification step (Step 7).
        max_tokens: Max tokens per completion.
        context_length: Context-window hint used to decide when to chunk.
        request_timeout: Per-request timeout in seconds.
        max_retries: Number of retries on transient failures.
    """

    base_url: str = DEFAULT_BASE_URL
    api_key: str = "lm-studio"
    model: str = DEFAULT_MODEL
    temperature: float = 0.35
    temperature_normalize: float = 0.2
    temperature_verify: float = 0.2
    temperature_unify: float = 0.2
    max_tokens: int = 3000
    context_length: int = 65536
    request_timeout: float = 600.0
    max_retries: int = 3

    def to_dict(self) -> dict[str, Any]:
        """Return a plain-dict representation."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LLMConfig":
        """Build an :class:`LLMConfig`, ignoring unknown keys."""
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in (data or {}).items() if k in known})


@dataclass
class ProjectConfig:
    """Top-level project configuration persisted as ``config.json``.

    Attributes:
        project_name: Used as the workspace sub-folder name.
        workspace_root: Root directory that contains all projects.
        llm: Nested :class:`LLMConfig`.
        last_ppt_path: Source path of last year's presentation (.pptx).
        last_report_path: Source path of last year's report (.hwp/.hwpx/.pdf).
        this_ppt_path: Source path of this year's presentation (.pptx).
        reference_docx_path: Optional DOCX used as pandoc ``--reference-doc``.
        log_level: ``"INFO"`` or ``"DEBUG"``.
    """

    project_name: str = "untitled"
    workspace_root: str = DEFAULT_WORKSPACE_ROOT
    llm: LLMConfig = field(default_factory=LLMConfig)
    last_ppt_path: Optional[str] = None
    last_report_path: Optional[str] = None
    this_ppt_path: Optional[str] = None
    reference_docx_path: Optional[str] = None
    log_level: str = "INFO"

    def to_dict(self) -> dict[str, Any]:
        """Return a nested plain-dict representation."""
        data = asdict(self)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ProjectConfig":
        """Build a :class:`ProjectConfig` from a (possibly partial) dict."""
        data = dict(data or {})
        llm = LLMConfig.from_dict(data.pop("llm", {}) or {})
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        kwargs = {k: v for k, v in data.items() if k in known and k != "llm"}
        return cls(llm=llm, **kwargs)

    def save(self, path: str | Path) -> Path:
        """Write the configuration to ``path`` as pretty UTF-8 JSON."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path

    @classmethod
    def load(cls, path: str | Path) -> "ProjectConfig":
        """Load configuration from a JSON file at ``path``."""
        raw = Path(path).read_text(encoding="utf-8")
        return cls.from_dict(json.loads(raw))
