"""Full-pipeline smoke test (Steps 1-7) with a mock LLM.

Uses real parsing (python-pptx / pdfplumber) on generated fixtures but a
:class:`ScriptedLLM` for every LLM call, so it runs anywhere with no LM Studio.
Asserts that each step writes the artifacts described in the workspace spec.
"""

from __future__ import annotations

from report_gen.pipeline.runner import PipelineRunner
from report_gen.tests.fakes import ScriptedLLM
from report_gen.tests.fixtures.generate import make_sample_pdf, make_sample_pptx
from report_gen.utils.config import ProjectConfig
from report_gen.utils.workspace import Workspace


def _prepare(tmp_path):
    inputs = tmp_path / "sources"
    last_ppt = make_sample_pptx(inputs / "last.pptx", titles=["회사 개요", "시장 규모"])
    this_ppt = make_sample_pptx(inputs / "this.pptx", titles=["회사 개요", "시장 규모"])
    last_report = make_sample_pdf(inputs / "last_report.pdf")

    ws = Workspace(tmp_path / "ws", "통합테스트")
    ws.create()
    cfg = ProjectConfig(
        project_name="통합테스트",
        workspace_root=str(tmp_path / "ws"),
        last_ppt_path=str(last_ppt),
        last_report_path=str(last_report),
        this_ppt_path=str(this_ppt),
    )
    return ws, cfg


def test_full_pipeline_produces_all_artifacts(tmp_path):
    ws, cfg = _prepare(tmp_path)
    logs: list[str] = []
    runner = PipelineRunner(cfg, ws, ScriptedLLM(), progress=logs.append)

    result = runner.run_all(confirm=lambda step: True)

    # Step 1: inputs copied.
    assert ws.last_ppt_input.exists()
    assert ws.this_ppt_input.exists()
    assert ws.last_report_pdf.exists()

    # Step 2: normalized markdown.
    assert ws.last_ppt_md.exists()
    assert ws.this_ppt_md.exists()
    assert ws.last_hwp_md.exists()
    assert "<!-- id: SL-1 -->" in ws.last_ppt_md.read_text(encoding="utf-8")

    # Step 3: mapping JSON (a list).
    import json

    mapping_data = json.loads(ws.last_mapping_json.read_text(encoding="utf-8"))
    assert isinstance(mapping_data, list) and mapping_data

    # Step 4: TOC JSON.
    toc = json.loads(ws.this_toc_json.read_text(encoding="utf-8"))
    assert toc["toc"][0]["id"] == "S1"

    # Step 5: per-section draft.
    assert ws.draft_path("S1.1").exists()
    assert "2025년 자료" in ws.draft_path("S1.1").read_text(encoding="utf-8")

    # Step 6: per-section verification.
    assert ws.verify_path("S1.1").exists()
    assert "issues: 0" in ws.verify_path("S1.1").read_text(encoding="utf-8")

    # Step 7: final markdown (docx optional depending on pandoc availability).
    assert ws.final_md.exists()
    final = ws.final_md.read_text(encoding="utf-8")
    assert "## 요약" in final and "## 서론" in final and "## 결론" in final
    assert result["final_md"] == ws.final_md
    assert logs  # progress was reported


def test_pipeline_pauses_at_step4_when_confirm_declines(tmp_path):
    """Declining the Step-4 confirmation stops before Step 5 (no drafts)."""
    ws, cfg = _prepare(tmp_path)
    runner = PipelineRunner(cfg, ws, ScriptedLLM())

    result = runner.run_all(confirm=lambda step: step != 4)

    assert ws.this_toc_json.exists()  # Step 4 output written
    assert not ws.draft_path("S1.1").exists()  # Step 5 not run
    assert result["final_md"] is None


def test_step5_partial_regeneration(tmp_path):
    """Only requested section ids are regenerated (partial re-run)."""
    ws, cfg = _prepare(tmp_path)
    runner = PipelineRunner(cfg, ws, ScriptedLLM())
    runner.step1_parse()
    runner.step2_normalize()
    runner.step3_mapping()
    runner.step4_design_toc()

    generated = runner.step5_generate(only_ids=["S1.1"])
    assert generated == ["S1.1"]

    # skip_existing avoids regenerating an existing draft.
    again = runner.step5_generate(skip_existing=True)
    assert again == []
