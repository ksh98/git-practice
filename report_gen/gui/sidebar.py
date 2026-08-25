"""Left sidebar (fixed 260px): project, workspace, LLM settings, inputs."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from report_gen.utils.config import (
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    DEFAULT_WORKSPACE_ROOT,
    LLMConfig,
    ProjectConfig,
)

SIDEBAR_WIDTH = 260


class Sidebar(QWidget):
    """Configuration sidebar; emits :attr:`testConnectionRequested`."""

    testConnectionRequested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(SIDEBAR_WIDTH)
        self._last_ppt: Optional[str] = None
        self._last_report: Optional[str] = None
        self._this_ppt: Optional[str] = None
        self._build()

    # -- construction -------------------------------------------------------
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)

        # Project + workspace.
        proj_box = QGroupBox("프로젝트")
        proj_form = QFormLayout(proj_box)
        self.project_name = QLineEdit("untitled")
        proj_form.addRow("프로젝트명", self.project_name)

        ws_row = QHBoxLayout()
        self.workspace_root = QLineEdit(DEFAULT_WORKSPACE_ROOT)
        ws_btn = QPushButton("...")
        ws_btn.setFixedWidth(30)
        ws_btn.clicked.connect(self._choose_workspace)
        ws_row.addWidget(self.workspace_root)
        ws_row.addWidget(ws_btn)
        proj_form.addRow("워크스페이스", ws_row)
        root.addWidget(proj_box)

        # LLM settings.
        llm_box = QGroupBox("LM Studio API")
        llm_form = QFormLayout(llm_box)
        self.base_url = QLineEdit(DEFAULT_BASE_URL)
        self.model = QLineEdit(DEFAULT_MODEL)
        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0.0, 2.0)
        self.temperature.setSingleStep(0.05)
        self.temperature.setValue(0.35)
        self.max_tokens = QSpinBox()
        self.max_tokens.setRange(256, 32768)
        self.max_tokens.setValue(3000)
        self.context_length = QSpinBox()
        self.context_length.setRange(2048, 1_048_576)
        self.context_length.setValue(65536)
        llm_form.addRow("Base URL", self.base_url)
        llm_form.addRow("Model", self.model)
        llm_form.addRow("Temperature", self.temperature)
        llm_form.addRow("Max tokens", self.max_tokens)
        llm_form.addRow("Context len", self.context_length)
        self.test_btn = QPushButton("연결 테스트")
        self.test_btn.clicked.connect(self.testConnectionRequested.emit)
        llm_form.addRow(self.test_btn)
        self.conn_status = QLabel("미확인")
        llm_form.addRow("상태", self.conn_status)
        root.addWidget(llm_box)

        # Input files.
        files_box = QGroupBox("입력 파일")
        files_layout = QVBoxLayout(files_box)
        self.last_ppt_label = QLabel("작년 PPT: (미선택)")
        self.last_report_label = QLabel("작년 HWP/PDF: (미선택)")
        self.this_ppt_label = QLabel("올해 PPT: (미선택)")
        for label, handler in (
            ("작년 PPT 선택", self._choose_last_ppt),
            ("작년 HWP/PDF 선택", self._choose_last_report),
            ("올해 PPT 선택", self._choose_this_ppt),
        ):
            btn = QPushButton(label)
            btn.clicked.connect(handler)
            files_layout.addWidget(btn)
        for lbl in (self.last_ppt_label, self.last_report_label, self.this_ppt_label):
            lbl.setWordWrap(True)
            files_layout.addWidget(lbl)
        root.addWidget(files_box)
        root.addStretch(1)

    # -- file pickers -------------------------------------------------------
    def _choose_workspace(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "워크스페이스 폴더 선택")
        if path:
            self.workspace_root.setText(path)

    def _choose_last_ppt(self) -> None:
        self._last_ppt = self._pick_file("작년 PPT 선택", "PowerPoint (*.pptx)")
        self.last_ppt_label.setText(f"작년 PPT: {_name(self._last_ppt)}")

    def _choose_last_report(self) -> None:
        self._last_report = self._pick_file(
            "작년 HWP/PDF 선택", "보고서 (*.hwp *.hwpx *.pdf)"
        )
        self.last_report_label.setText(f"작년 HWP/PDF: {_name(self._last_report)}")

    def _choose_this_ppt(self) -> None:
        self._this_ppt = self._pick_file("올해 PPT 선택", "PowerPoint (*.pptx)")
        self.this_ppt_label.setText(f"올해 PPT: {_name(self._this_ppt)}")

    def _pick_file(self, caption: str, filt: str) -> Optional[str]:
        path, _ = QFileDialog.getOpenFileName(self, caption, "", filt)
        return path or None

    # -- state --------------------------------------------------------------
    def set_connection_status(self, text: str) -> None:
        """Update the connection-status label."""
        self.conn_status.setText(text)

    def to_config(self) -> ProjectConfig:
        """Build a :class:`ProjectConfig` from the current field values."""
        llm = LLMConfig(
            base_url=self.base_url.text().strip(),
            model=self.model.text().strip(),
            temperature=self.temperature.value(),
            max_tokens=self.max_tokens.value(),
            context_length=self.context_length.value(),
        )
        return ProjectConfig(
            project_name=self.project_name.text().strip() or "untitled",
            workspace_root=self.workspace_root.text().strip() or DEFAULT_WORKSPACE_ROOT,
            llm=llm,
            last_ppt_path=self._last_ppt,
            last_report_path=self._last_report,
            this_ppt_path=self._this_ppt,
        )

    def load_config(self, cfg: ProjectConfig) -> None:
        """Populate fields from an existing :class:`ProjectConfig`."""
        self.project_name.setText(cfg.project_name)
        self.workspace_root.setText(cfg.workspace_root)
        self.base_url.setText(cfg.llm.base_url)
        self.model.setText(cfg.llm.model)
        self.temperature.setValue(cfg.llm.temperature)
        self.max_tokens.setValue(cfg.llm.max_tokens)
        self.context_length.setValue(cfg.llm.context_length)
        self._last_ppt = cfg.last_ppt_path
        self._last_report = cfg.last_report_path
        self._this_ppt = cfg.this_ppt_path
        self.last_ppt_label.setText(f"작년 PPT: {_name(self._last_ppt)}")
        self.last_report_label.setText(f"작년 HWP/PDF: {_name(self._last_report)}")
        self.this_ppt_label.setText(f"올해 PPT: {_name(self._this_ppt)}")


def _name(path: Optional[str]) -> str:
    """Return a display file name for ``path`` (or a placeholder)."""
    return Path(path).name if path else "(미선택)"
