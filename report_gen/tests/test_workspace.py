"""Tests for workspace creation and resume detection."""

from __future__ import annotations

import pytest

from report_gen.utils.config import ProjectConfig
from report_gen.utils.workspace import Workspace, find_project


def test_create_builds_full_tree(tmp_path):
    ws = Workspace(tmp_path, "프로젝트A")
    ws.create()

    assert ws.project_dir.exists()
    for sub in Workspace.SUBDIRS:
        assert (ws.project_dir / sub).is_dir(), f"missing {sub}"


def test_empty_project_name_rejected(tmp_path):
    with pytest.raises(ValueError):
        Workspace(tmp_path, "   ")


def test_existing_artifacts_detection(tmp_path):
    ws = Workspace(tmp_path, "proj")
    ws.create()

    arts = ws.existing_artifacts()
    assert arts["last_ppt_md"] is False
    assert arts["final_md"] is False

    ws.last_ppt_md.write_text("# hi", encoding="utf-8")
    ws.draft_path("S1.1").write_text("draft", encoding="utf-8")

    arts = ws.existing_artifacts()
    assert arts["last_ppt_md"] is True
    assert arts["drafts"] is True
    assert "S1.1" in ws.draft_ids()


def test_find_project_roundtrip(tmp_path):
    assert find_project(tmp_path, "proj") is None
    Workspace(tmp_path, "proj").create()
    assert find_project(tmp_path, "proj") is not None


def test_config_save_load_roundtrip(tmp_path):
    ws = Workspace(tmp_path, "proj")
    ws.create()
    cfg = ProjectConfig(project_name="proj", workspace_root=str(tmp_path))
    cfg.llm.model = "my-model"
    cfg.save(ws.config_path)

    loaded = ProjectConfig.load(ws.config_path)
    assert loaded.project_name == "proj"
    assert loaded.llm.model == "my-model"
    assert loaded.llm.temperature == cfg.llm.temperature


def test_safe_section_filename(tmp_path):
    """Section ids with path separators are sanitized into a single file."""
    ws = Workspace(tmp_path, "proj")
    ws.create()
    p = ws.draft_path("S1/1")
    assert p.parent == ws.drafts_dir
    assert "/" not in p.name
