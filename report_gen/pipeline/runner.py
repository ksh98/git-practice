"""Pipeline orchestrator wiring Steps 1-7 together.

``PipelineRunner`` is deliberately Qt-free: it takes a ``progress`` callback and
a ``cancel_event`` so both the GUI worker thread and the headless integration
test can drive it identically.  Every step reads its inputs from disk and writes
its outputs to disk, which is what makes the pipeline resumable across restarts
(the "재개 가능" requirement).

Design decision (documented here per the spec's "결정 사유" rule): parsed
Step-1 output is cached as JSON under ``work/_*.json`` so Step 2 can be re-run
without re-parsing the source files.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from report_gen.pipeline import generator, integrator, mapping, normalize, parsers
from report_gen.pipeline.parsers import PageData, SlideData
from report_gen.utils.config import ProjectConfig
from report_gen.utils.prompt_loader import PromptLibrary, default_library
from report_gen.utils.workspace import Workspace

ProgressCB = Callable[[str], None] | None

STEP_TITLES = {
    1: "파싱",
    2: "마크다운 정규화",
    3: "작년 매핑",
    4: "올해 목차 설계",
    5: "섹션별 생성",
    6: "자체 검증",
    7: "통합",
}


class PipelineRunner:
    """Run the 7-step report-generation pipeline against one workspace."""

    def __init__(
        self,
        config: ProjectConfig,
        workspace: Workspace,
        client: Any,
        prompts: PromptLibrary | None = None,
        logger: Any | None = None,
        progress: ProgressCB = None,
    ) -> None:
        """Create a runner.

        Args:
            config: Project configuration (input paths + LLM settings).
            workspace: Target workspace (must already be created).
            client: LLM client exposing ``chat`` / ``chat_json``.
            prompts: Prompt library (defaults to packaged prompts).
            logger: Optional logger.
            progress: Optional progress callback (str -> None).
        """
        self.config = config
        self.workspace = workspace
        self.client = client
        self.prompts = prompts or default_library()
        self.logger = logger
        self.progress = progress

    # -- intermediate parse cache paths -------------------------------------
    @property
    def _last_ppt_json(self) -> Path:
        return self.workspace.work_dir / "_last_ppt.slides.json"

    @property
    def _this_ppt_json(self) -> Path:
        return self.workspace.work_dir / "_this_ppt.slides.json"

    @property
    def _last_report_json(self) -> Path:
        return self.workspace.work_dir / "_last_report.pages.json"

    # -- Step 1 -------------------------------------------------------------
    def step1_parse(self) -> None:
        """Copy inputs into the workspace and parse them to cached JSON."""
        self._emit("Step 1: 입력 파일 파싱 시작")
        cfg = self.config
        if not (cfg.last_ppt_path and cfg.last_report_path and cfg.this_ppt_path):
            raise ValueError("입력 파일 3개가 모두 설정되어야 합니다")

        self.workspace.copy_input(cfg.last_ppt_path, self.workspace.last_ppt_input)
        self.workspace.copy_input(cfg.this_ppt_path, self.workspace.this_ppt_input)

        last_slides = parsers.parse_pptx(self.workspace.last_ppt_input)
        this_slides = parsers.parse_pptx(self.workspace.this_ppt_input)
        self._emit(f"작년 PPT {len(last_slides)}슬라이드, 올해 PPT {len(this_slides)}슬라이드 파싱")

        pages = parsers.parse_report_input(
            cfg.last_report_path, self.workspace.last_report_pdf, logger=self.logger
        )
        self._emit(f"작년 보고서 {len(pages)}페이지 파싱")

        parsers.dump_json(parsers.slides_to_dicts(last_slides), self._last_ppt_json)
        parsers.dump_json(parsers.slides_to_dicts(this_slides), self._this_ppt_json)
        parsers.dump_json(parsers.pages_to_dicts(pages), self._last_report_json)
        self._emit("Step 1 완료")

    # -- Step 2 -------------------------------------------------------------
    def step2_normalize(self) -> None:
        """Normalize all three documents into tagged markdown."""
        self._emit("Step 2: 마크다운 정규화 시작")
        last_slides = _load_slides(self._last_ppt_json)
        this_slides = _load_slides(self._this_ppt_json)
        pages = _load_pages(self._last_report_json)

        last_ppt_md = normalize.normalize_ppt(
            last_slides, self.client, self.config.llm, self.prompts, self.progress
        )
        self.workspace.last_ppt_md.write_text(last_ppt_md, encoding="utf-8")

        this_ppt_md = normalize.normalize_ppt(
            this_slides, self.client, self.config.llm, self.prompts, self.progress
        )
        self.workspace.this_ppt_md.write_text(this_ppt_md, encoding="utf-8")

        last_hwp_md = normalize.normalize_report(
            pages, self.client, self.config.llm, self.prompts, self.progress
        )
        self.workspace.last_hwp_md.write_text(last_hwp_md, encoding="utf-8")
        self._emit("Step 2 완료")

    # -- Step 3 -------------------------------------------------------------
    def step3_mapping(self) -> list[dict[str, Any]]:
        """Generate the last-year mapping JSON."""
        self._emit("Step 3: 작년 매핑 시작")
        last_ppt_md = self.workspace.last_ppt_md.read_text(encoding="utf-8")
        last_hwp_md = self.workspace.last_hwp_md.read_text(encoding="utf-8")
        result = mapping.generate_mapping(
            last_ppt_md, last_hwp_md, self.client, self.config.llm, self.prompts, self.progress
        )
        parsers.dump_json(result, self.workspace.last_mapping_json)
        self._emit("Step 3 완료")
        return result

    # -- Step 4 -------------------------------------------------------------
    def step4_design_toc(self) -> dict[str, Any]:
        """Design this year's TOC JSON (user reviews/edits before Step 5)."""
        self._emit("Step 4: 올해 목차 설계 시작")
        last_hwp_md = self.workspace.last_hwp_md.read_text(encoding="utf-8")
        this_ppt_md = self.workspace.this_ppt_md.read_text(encoding="utf-8")
        map_list = json.loads(self.workspace.last_mapping_json.read_text(encoding="utf-8"))
        toc = mapping.design_toc(
            last_hwp_md,
            map_list,
            this_ppt_md,
            self.client,
            self.config.llm,
            self.prompts,
            self.progress,
        )
        parsers.dump_json(toc, self.workspace.this_toc_json)
        self._emit("Step 4 완료 (사용자 검토·확정 필요)")
        return toc

    # -- Step 5 -------------------------------------------------------------
    def step5_generate(
        self, only_ids: list[str] | None = None, skip_existing: bool = False
    ) -> list[str]:
        """Generate section drafts (optionally a subset for regeneration)."""
        self._emit("Step 5: 섹션별 초안 생성 시작")
        toc, map_list, last_ppt_md, last_hwp_md, this_ppt_md = self._load_gen_inputs()
        generated = generator.generate_all(
            toc,
            map_list,
            last_ppt_md,
            last_hwp_md,
            this_ppt_md,
            self.client,
            self.config.llm,
            self.workspace,
            self.prompts,
            self.progress,
            only_ids=only_ids,
            skip_existing=skip_existing,
        )
        self._emit("Step 5 완료")
        return generated

    # -- Step 6 -------------------------------------------------------------
    def step6_verify(self, only_ids: list[str] | None = None) -> dict[str, int]:
        """Verify section drafts and write verification results."""
        from report_gen.pipeline import verifier

        self._emit("Step 6: 자체 검증 시작")
        toc = json.loads(self.workspace.this_toc_json.read_text(encoding="utf-8"))
        results = verifier.verify_all(
            toc,
            self.client,
            self.config.llm,
            self.workspace,
            self.prompts,
            self.progress,
            only_ids=only_ids,
        )
        self._emit("Step 6 완료")
        return results

    # -- Step 7 -------------------------------------------------------------
    def step7_integrate(self) -> dict[str, Path | None]:
        """Integrate drafts into the final report and convert to DOCX."""
        self._emit("Step 7: 통합 시작")
        toc = json.loads(self.workspace.this_toc_json.read_text(encoding="utf-8"))
        last_hwp_md = self.workspace.last_hwp_md.read_text(encoding="utf-8")
        result = integrator.integrate(
            toc,
            last_hwp_md,
            self.client,
            self.config.llm,
            self.workspace,
            self.prompts,
            self.progress,
            reference_docx=self.config.reference_docx_path,
            logger=self.logger,
        )
        self._emit("Step 7 완료")
        return result

    # -- full run -----------------------------------------------------------
    def run_all(self, confirm: Callable[[int], bool] | None = None) -> dict[str, Path | None]:
        """Run Steps 1-7 sequentially, pausing for confirmation after 4 and 7.

        Args:
            confirm: Called with the step number (4 or 7) that just finished;
                return ``True`` to proceed.  If ``None``, always proceeds.

        Returns:
            The Step-7 result dict.
        """
        self.step1_parse()
        self.step2_normalize()
        self.step3_mapping()
        self.step4_design_toc()
        if confirm is not None and not confirm(4):
            self._emit("Step 4 확정 대기 중 - 파이프라인 일시 중지")
            return {"final_md": None, "final_docx": None}
        self.step5_generate()
        self.step6_verify()
        result = self.step7_integrate()
        if confirm is not None:
            confirm(7)
        return result

    # -- helpers ------------------------------------------------------------
    def _load_gen_inputs(self):
        toc = json.loads(self.workspace.this_toc_json.read_text(encoding="utf-8"))
        map_list = json.loads(self.workspace.last_mapping_json.read_text(encoding="utf-8"))
        last_ppt_md = self.workspace.last_ppt_md.read_text(encoding="utf-8")
        last_hwp_md = self.workspace.last_hwp_md.read_text(encoding="utf-8")
        this_ppt_md = self.workspace.this_ppt_md.read_text(encoding="utf-8")
        return toc, map_list, last_ppt_md, last_hwp_md, this_ppt_md

    def _emit(self, message: str) -> None:
        if self.logger is not None:
            self.logger.info(message)
        if self.progress is not None:
            self.progress(message)


def _load_slides(path: Path) -> list[SlideData]:
    """Load cached slide dicts back into :class:`SlideData` objects."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [SlideData(**d) for d in data]


def _load_pages(path: Path) -> list[PageData]:
    """Load cached page dicts back into :class:`PageData` objects."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [PageData(**d) for d in data]
