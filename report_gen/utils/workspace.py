"""Workspace folder/file management.

A :class:`Workspace` owns the on-disk layout for one project::

    {workspace_root}/{project_name}/
    ├── input/    (copies of the 3 source files + converted PDF)
    ├── work/     (normalized markdown, mapping json, toc json)
    ├── drafts/   (per-section drafts)
    ├── verify/   (per-section verification results)
    ├── output/   (final_report.md / .docx)
    ├── logs/     (timestamped log files)
    └── config.json

All paths are built with :class:`pathlib.Path` so Windows/Linux separators and
Korean file names are handled uniformly (see the "Windows 경로 구분자" and
"한글 파일명" requirements).
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional


class Workspace:
    """Manage the directory tree and artifact paths for a single project."""

    #: Sub-directories created for every project.
    SUBDIRS = ("input", "work", "drafts", "verify", "output", "logs")

    def __init__(self, root: str | Path, project_name: str) -> None:
        """Create a workspace handle.

        Args:
            root: Workspace root directory (``~`` is expanded).
            project_name: Project folder name; must be non-empty.
        """
        if not project_name or not project_name.strip():
            raise ValueError("project_name must not be empty")
        self.root = Path(root).expanduser()
        self.project_name = project_name.strip()

    # -- core directories ---------------------------------------------------
    @property
    def project_dir(self) -> Path:
        """Return ``{root}/{project_name}``."""
        return self.root / self.project_name

    @property
    def input_dir(self) -> Path:
        return self.project_dir / "input"

    @property
    def work_dir(self) -> Path:
        return self.project_dir / "work"

    @property
    def drafts_dir(self) -> Path:
        return self.project_dir / "drafts"

    @property
    def verify_dir(self) -> Path:
        return self.project_dir / "verify"

    @property
    def output_dir(self) -> Path:
        return self.project_dir / "output"

    @property
    def logs_dir(self) -> Path:
        return self.project_dir / "logs"

    @property
    def config_path(self) -> Path:
        return self.project_dir / "config.json"

    # -- named artifacts ----------------------------------------------------
    @property
    def last_ppt_input(self) -> Path:
        return self.input_dir / "last_ppt.pptx"

    @property
    def last_report_pdf(self) -> Path:
        return self.input_dir / "last_report.pdf"

    @property
    def this_ppt_input(self) -> Path:
        return self.input_dir / "this_ppt.pptx"

    @property
    def last_ppt_md(self) -> Path:
        return self.work_dir / "last_ppt.md"

    @property
    def last_hwp_md(self) -> Path:
        return self.work_dir / "last_hwp.md"

    @property
    def this_ppt_md(self) -> Path:
        return self.work_dir / "this_ppt.md"

    @property
    def last_mapping_json(self) -> Path:
        return self.work_dir / "last_mapping.json"

    @property
    def this_toc_json(self) -> Path:
        return self.work_dir / "this_toc.json"

    @property
    def final_md(self) -> Path:
        return self.output_dir / "final_report.md"

    @property
    def final_docx(self) -> Path:
        return self.output_dir / "final_report.docx"

    def draft_path(self, section_id: str) -> Path:
        """Return the draft path for ``section_id``."""
        return self.drafts_dir / f"{_safe(section_id)}.md"

    def verify_path(self, section_id: str) -> Path:
        """Return the verification-result path for ``section_id``."""
        return self.verify_dir / f"{_safe(section_id)}.md"

    # -- lifecycle ----------------------------------------------------------
    def exists(self) -> bool:
        """Return ``True`` if the project directory already exists."""
        return self.project_dir.exists()

    def create(self, overwrite: bool = False) -> Path:
        """Create the full directory tree.

        Args:
            overwrite: When ``True`` and the project already exists, remove the
                existing directory first. When ``False`` existing folders are
                left in place (idempotent create).

        Returns:
            The project directory path.
        """
        if overwrite and self.project_dir.exists():
            shutil.rmtree(self.project_dir)
        self.project_dir.mkdir(parents=True, exist_ok=True)
        for sub in self.SUBDIRS:
            (self.project_dir / sub).mkdir(parents=True, exist_ok=True)
        return self.project_dir

    def copy_input(self, src: str | Path, dest: Path) -> Path:
        """Copy ``src`` into the ``input/`` folder as ``dest`` and return it."""
        src = Path(src).expanduser()
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        return dest

    # -- resume support -----------------------------------------------------
    def existing_artifacts(self) -> dict[str, bool]:
        """Report which pipeline artifacts already exist.

        Used by the GUI to decide which steps can be resumed after a restart
        (the "재개 가능" requirement).

        Returns:
            Mapping of artifact key -> whether the file exists.
        """
        return {
            "last_ppt_md": self.last_ppt_md.exists(),
            "last_hwp_md": self.last_hwp_md.exists(),
            "this_ppt_md": self.this_ppt_md.exists(),
            "last_mapping_json": self.last_mapping_json.exists(),
            "this_toc_json": self.this_toc_json.exists(),
            "drafts": self.drafts_dir.exists() and any(self.drafts_dir.glob("*.md")),
            "verify": self.verify_dir.exists() and any(self.verify_dir.glob("*.md")),
            "final_md": self.final_md.exists(),
            "final_docx": self.final_docx.exists(),
        }

    def draft_ids(self) -> list[str]:
        """Return the section ids that currently have a draft file."""
        if not self.drafts_dir.exists():
            return []
        return sorted(p.stem for p in self.drafts_dir.glob("*.md"))


def _safe(name: str) -> str:
    """Make ``name`` safe to use as a file stem (keep Korean, drop separators)."""
    bad = '<>:"/\\|?*'
    cleaned = "".join("_" if c in bad else c for c in str(name)).strip()
    return cleaned or "section"


def find_project(root: str | Path, project_name: str) -> Optional[Workspace]:
    """Return a :class:`Workspace` if the project already exists, else ``None``."""
    ws = Workspace(root, project_name)
    return ws if ws.exists() else None
