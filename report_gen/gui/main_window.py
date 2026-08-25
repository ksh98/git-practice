"""Main application window: sidebar + 7 step tabs + toolbar + status bar."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import Qt, QThread, QTimer
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QTabWidget,
    QWidget,
)

from report_gen.gui.section_list import SectionList
from report_gen.gui.sidebar import Sidebar
from report_gen.gui.step_panel import StepPanel
from report_gen.gui.toc_editor import TocEditor
from report_gen.gui.worker import PipelineWorker
from report_gen.pipeline.llm_client import LMStudioClient
from report_gen.pipeline.mapping import flatten_toc
from report_gen.pipeline.runner import STEP_TITLES, PipelineRunner
from report_gen.utils.config import ProjectConfig
from report_gen.utils.logger import setup_logger
from report_gen.utils.workspace import Workspace

_STEP_DESCRIPTIONS = {
    1: "입력 파일(PPT/HWP/PDF)을 파싱하고 워크스페이스에 복사합니다.",
    2: "세 문서를 구조화된 마크다운으로 정규화합니다 (LLM).",
    3: "작년 PPT ↔ 작년 보고서 섹션 대응 관계를 JSON으로 만듭니다 (LLM).",
    4: "작년 매핑과 올해 PPT로 올해 목차를 설계합니다. 트리에서 검토·수정 후 확정하세요.",
    5: "확정된 목차를 순회하며 각 섹션 초안을 생성합니다 (LLM). 개별 재생성 가능.",
    6: "각 초안의 환각·연도 혼동·스타일 이탈을 검증합니다 (LLM).",
    7: "서론·결론·요약 생성 → 톤 통일 → DOCX 변환. 완료 후 확정하세요.",
}


class MainWindow(QMainWindow):
    """Top-level window orchestrating the 7-step pipeline."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("로컬 LLM 보고서 생성기")
        self.resize(1200, 800)

        self.config: Optional[ProjectConfig] = None
        self.workspace: Optional[Workspace] = None
        self.client: Optional[LMStudioClient] = None
        self.runner: Optional[PipelineRunner] = None
        self.cancel_event = threading.Event()
        self.logger = setup_logger("report_gen.gui", level="INFO")

        self._thread: Optional[QThread] = None
        self._worker: Optional[PipelineWorker] = None
        self._auto_queue: list[int] = []
        self._last_tokens = 0
        self._run_started: Optional[float] = None
        self._active_step = 0

        self._build_ui()
        self._build_timer()

    # -- UI construction ----------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)

        self.sidebar = Sidebar()
        self.sidebar.testConnectionRequested.connect(self.on_test_connection)
        layout.addWidget(self.sidebar)

        self.tabs = QTabWidget()
        self.panels: dict[int, StepPanel] = {}
        self.toc_editor = TocEditor()
        self.section_list = SectionList()
        self.section_list.regenerateRequested.connect(self.on_regenerate_section)
        self.section_list.viewRequested.connect(self.on_view_section)
        self.verify_list = SectionList()
        self.verify_list.viewRequested.connect(self.on_view_verify)

        for step in range(1, 8):
            extra: Optional[QWidget] = None
            if step == 4:
                extra = self.toc_editor
            elif step == 5:
                extra = self.section_list
            elif step == 6:
                extra = self.verify_list
            panel = StepPanel(
                step,
                STEP_TITLES[step],
                _STEP_DESCRIPTIONS[step],
                needs_confirm=step in (4, 7),
                extra_widget=extra,
            )
            panel.runRequested.connect(self.on_run_step)
            panel.openResultRequested.connect(self.on_open_result)
            panel.confirmed.connect(self.on_step_confirmed)
            self.panels[step] = panel
            self.tabs.addTab(panel, f"{step}. {STEP_TITLES[step]}")
        layout.addWidget(self.tabs, stretch=1)

        self.setCentralWidget(central)
        self._build_toolbar()
        self._build_statusbar()

    def _build_toolbar(self) -> None:
        toolbar = self.addToolBar("main")
        toolbar.setMovable(False)
        run_all = QAction("전체 파이프라인 실행", self)
        run_all.triggered.connect(self.on_run_all)
        stop = QAction("중단", self)
        stop.triggered.connect(self.on_cancel)
        open_ws = QAction("워크스페이스 열기", self)
        open_ws.triggered.connect(self.on_open_workspace)
        toolbar.addAction(run_all)
        toolbar.addAction(stop)
        toolbar.addSeparator()
        toolbar.addAction(open_ws)

    def _build_statusbar(self) -> None:
        self.status = self.statusBar()
        self._update_status("대기 중")

    def _build_timer(self) -> None:
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # -- project/runner setup ----------------------------------------------
    def _ensure_project(self) -> bool:
        """Create/refresh workspace, client and runner from the sidebar.

        Returns ``True`` on success, ``False`` if the user cancelled.
        """
        cfg = self.sidebar.to_config()
        ws = Workspace(cfg.workspace_root, cfg.project_name)
        if ws.exists() and self.workspace is None:
            reply = QMessageBox.question(
                self,
                "기존 워크스페이스",
                f"'{ws.project_dir}' 가 이미 존재합니다. 기존 산출물을 유지하고 "
                f"이어서 진행할까요?\n(아니오 = 새로 덮어쓰기)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            ws.create(overwrite=reply == QMessageBox.StandardButton.No)
        else:
            ws.create(overwrite=False)

        self.config = cfg
        self.workspace = ws
        cfg.save(ws.config_path)
        self.logger = setup_logger(
            "report_gen.gui", log_dir=ws.logs_dir, level=cfg.log_level
        )
        self.cancel_event = threading.Event()
        self.client = LMStudioClient(
            cfg.llm,
            logger=self.logger,
            token_callback=self._on_tokens,
            cancel_event=self.cancel_event,
        )
        self.runner = PipelineRunner(
            cfg, ws, self.client, logger=self.logger
        )
        return True

    # -- connection test ----------------------------------------------------
    def on_test_connection(self) -> None:
        """Test the LM Studio endpoint via ``/v1/models`` (off the GUI thread)."""
        cfg = self.sidebar.to_config()
        client = LMStudioClient(cfg.llm)
        self.sidebar.set_connection_status("확인 중...")

        def work(progress: Callable[[str], None]) -> list[str]:
            return client.test_connection()

        self._run_async(
            work,
            on_done=lambda ids: self.sidebar.set_connection_status(
                f"연결됨 ({len(ids)} 모델)"
            ),
            on_fail=lambda msg: self.sidebar.set_connection_status("연결 실패"),
            panel=None,
        )

    # -- run one step -------------------------------------------------------
    def on_run_step(self, step: int) -> None:
        """Run a single step from its panel's 실행 button."""
        if not self._ensure_project():
            return
        self._start_step(step, auto=False)

    def _start_step(self, step: int, auto: bool) -> None:
        assert self.runner is not None
        panel = self.panels[step]
        panel.clear_log()
        panel.set_status("running")
        self._active_step = step
        self._run_started = time.monotonic()
        self.cancel_event.clear()

        func = self._make_step_callable(step)
        self._run_async(
            func,
            on_done=lambda result, s=step: self._on_step_done(s, result, auto),
            on_fail=lambda msg, s=step: self._on_step_failed(s, msg),
            panel=panel,
        )

    def _make_step_callable(self, step: int) -> Callable[..., Any]:
        """Return a ``func(progress)`` that runs ``step`` with progress routing."""
        runner = self.runner
        assert runner is not None

        def func(progress: Callable[[str], None]) -> Any:
            runner.progress = progress
            if step == 1:
                return runner.step1_parse()
            if step == 2:
                return runner.step2_normalize()
            if step == 3:
                return runner.step3_mapping()
            if step == 4:
                return runner.step4_design_toc()
            if step == 5:
                return runner.step5_generate(skip_existing=False)
            if step == 6:
                return runner.step6_verify()
            if step == 7:
                return runner.step7_integrate()
            raise ValueError(f"unknown step {step}")

        return func

    def _on_step_done(self, step: int, result: Any, auto: bool) -> None:
        panel = self.panels[step]
        panel.set_status("done")
        panel.append_log(f"[완료] Step {step}")
        if step == 4 and isinstance(result, dict):
            self.toc_editor.load_toc(result)
        if step == 5:
            self._refresh_section_list()
        if step == 6 and isinstance(result, dict):
            for sid, count in result.items():
                self.verify_list.set_verify(sid, count)
                self.verify_list.set_status(sid, "done")
        if step == 7:
            QMessageBox.information(
                self, "완료", "통합이 완료되었습니다. 출력 폴더를 확인하세요."
            )
        self._update_status(f"Step {step} 완료")
        # Auto pipeline advancement (pause after 4 and 7).
        if auto and step not in (4, 7):
            self._advance_auto()
        elif auto and step == 4:
            self._update_status("Step 4 검토 후 '확정' 버튼을 눌러 계속하세요")

    def _on_step_failed(self, step: int, msg: str) -> None:
        panel = self.panels[step]
        panel.set_status("failed")
        panel.append_log(f"[실패] {msg}")
        self._auto_queue.clear()
        QMessageBox.critical(self, f"Step {step} 실패", msg)

    # -- confirmation (steps 4 & 7) ----------------------------------------
    def on_step_confirmed(self, step: int) -> None:
        """Handle the 검토 완료 button for steps 4 and 7."""
        if step == 4:
            # Persist any user edits to the TOC before continuing.
            if self.workspace is not None:
                from report_gen.pipeline.parsers import dump_json

                edited = self.toc_editor.to_toc()
                dump_json(edited, self.workspace.this_toc_json)
                self._refresh_section_list()
            QMessageBox.information(self, "확정", "목차가 확정되었습니다.")
            if self._auto_queue:
                self._advance_auto()
        elif step == 7:
            QMessageBox.information(self, "확정", "최종 보고서 검토가 완료되었습니다.")

    # -- full pipeline ------------------------------------------------------
    def on_run_all(self) -> None:
        """Run Steps 1-7, pausing for confirmation after 4 and 7."""
        if not self._ensure_project():
            return
        self._auto_queue = [1, 2, 3, 4, 5, 6, 7]
        self._advance_auto()

    def _advance_auto(self) -> None:
        if not self._auto_queue:
            return
        step = self._auto_queue.pop(0)
        self.tabs.setCurrentIndex(step - 1)
        self._start_step(step, auto=True)

    # -- section regeneration ----------------------------------------------
    def on_regenerate_section(self, section_id: str) -> None:
        """Regenerate a single section draft (Step 5 partial re-run)."""
        if self.runner is None:
            QMessageBox.warning(self, "안내", "먼저 파이프라인을 실행하세요.")
            return
        self.section_list.set_status(section_id, "running")

        def func(progress: Callable[[str], None]) -> Any:
            self.runner.progress = progress
            return self.runner.step5_generate(only_ids=[section_id])

        self._run_async(
            func,
            on_done=lambda _r, s=section_id: self.section_list.set_status(s, "done"),
            on_fail=lambda msg, s=section_id: self.section_list.set_status(s, "failed"),
            panel=self.panels[5],
        )

    def _refresh_section_list(self) -> None:
        if self.workspace is None or not self.workspace.this_toc_json.exists():
            return
        import json

        toc = json.loads(self.workspace.this_toc_json.read_text(encoding="utf-8"))
        leaves = flatten_toc(toc)
        self.section_list.set_sections(leaves)
        self.verify_list.set_sections(leaves)
        for sid in self.workspace.draft_ids():
            self.section_list.set_status(sid, "done")

    def on_view_section(self, section_id: str) -> None:
        if self.workspace is not None:
            self._open_path(self.workspace.draft_path(section_id))

    def on_view_verify(self, section_id: str) -> None:
        if self.workspace is not None:
            self._open_path(self.workspace.verify_path(section_id))

    # -- results / workspace ------------------------------------------------
    def on_open_result(self, step: int) -> None:
        """Open the primary artifact for ``step`` in the system default app."""
        if self.workspace is None:
            return
        ws = self.workspace
        targets = {
            1: ws.input_dir,
            2: ws.last_ppt_md,
            3: ws.last_mapping_json,
            4: ws.this_toc_json,
            5: ws.drafts_dir,
            6: ws.verify_dir,
            7: ws.final_md,
        }
        self._open_path(targets.get(step, ws.project_dir))

    def on_open_workspace(self) -> None:
        if self.workspace is not None:
            self._open_path(self.workspace.project_dir)
        else:
            QMessageBox.information(self, "안내", "아직 워크스페이스가 없습니다.")

    def _open_path(self, path: Path) -> None:
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:
            QMessageBox.warning(self, "안내", f"파일이 아직 없습니다:\n{path}")

    # -- cancellation -------------------------------------------------------
    def on_cancel(self) -> None:
        """Request cooperative cancellation of the running step."""
        self.cancel_event.set()
        self._auto_queue.clear()
        self._update_status("중단 요청됨...")

    # -- async plumbing -----------------------------------------------------
    def _run_async(
        self,
        func: Callable[..., Any],
        on_done: Callable[[Any], None],
        on_fail: Callable[[str], None],
        panel: Optional[StepPanel],
    ) -> None:
        """Run ``func`` on a QThread, wiring progress/finished/failed."""
        if self._thread is not None and self._thread.isRunning():
            QMessageBox.warning(self, "안내", "다른 작업이 실행 중입니다.")
            return
        thread = QThread()
        worker = PipelineWorker(func)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        if panel is not None:
            worker.progress.connect(panel.append_log)
        worker.progress.connect(self._update_status)

        def cleanup() -> None:
            thread.quit()
            thread.wait()
            self._thread = None
            self._worker = None

        worker.finished.connect(lambda r: (on_done(r), cleanup()))
        worker.failed.connect(lambda m: (on_fail(m), cleanup()))
        self._thread = thread
        self._worker = worker
        thread.start()

    def _on_tokens(self, response: Any) -> None:
        """Token callback (runs on worker thread; only stores a value)."""
        self._last_tokens = getattr(response, "total_tokens", 0)

    def _tick(self) -> None:
        """1-second GUI-thread timer: refresh elapsed time / tokens."""
        running = self._thread is not None and self._thread.isRunning()
        if running and self._run_started is not None:
            elapsed = int(time.monotonic() - self._run_started)
            self.status.showMessage(
                f"실행 중: Step {self._active_step} | 경과 {elapsed}s "
                f"| 마지막 응답 {self._last_tokens} 토큰"
            )

    def _update_status(self, message: str) -> None:
        self.status.showMessage(message)
