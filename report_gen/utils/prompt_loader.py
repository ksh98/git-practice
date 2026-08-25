"""Load and render prompt templates from the ``prompts/`` folder.

Prompts are kept as plain ``.txt`` files so end users can tweak them without
touching Python.  Variable substitution uses :meth:`str.format`, so literal
braces in a prompt must be doubled (``{{`` / ``}}``).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

# Default location: <repo>/report_gen/prompts
_DEFAULT_DIR = Path(__file__).resolve().parent.parent / "prompts"


class PromptLibrary:
    """Read prompt templates from a directory and render them with variables."""

    def __init__(self, prompts_dir: str | Path | None = None) -> None:
        """Create a library rooted at ``prompts_dir`` (defaults to package dir)."""
        self.prompts_dir = Path(prompts_dir) if prompts_dir else _DEFAULT_DIR

    def path(self, name: str) -> Path:
        """Return the absolute path of prompt ``name`` (``.txt`` optional)."""
        if not name.endswith(".txt"):
            name = f"{name}.txt"
        return self.prompts_dir / name

    def load(self, name: str) -> str:
        """Return the raw template text for prompt ``name``.

        Raises:
            FileNotFoundError: If the template does not exist.
        """
        path = self.path(name)
        if not path.exists():
            raise FileNotFoundError(f"Prompt template not found: {path}")
        return path.read_text(encoding="utf-8")

    def render(self, name: str, **kwargs: object) -> str:
        """Load prompt ``name`` and substitute ``{placeholders}`` with kwargs."""
        template = self.load(name)
        try:
            return template.format(**kwargs)
        except KeyError as exc:  # missing variable -> clearer error
            raise KeyError(
                f"Prompt '{name}' requires variable {exc} that was not provided"
            ) from exc


@lru_cache(maxsize=1)
def default_library() -> PromptLibrary:
    """Return a cached :class:`PromptLibrary` for the packaged prompts."""
    return PromptLibrary()
