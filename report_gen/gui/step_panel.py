"""Common widget for one pipeline step (title, run, status, log, result)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

# Status -> (label text, CSS color).
_STATUS = {
    "pending": ("대기", "#888888"),
    "running": ("실행 중", "#1565c0"),
    "done": ("완료", "#2e7d32"),
    "failed": ("실패", "#c62828"),
}


class StepPanel(QWidget):
    """A single step's controls and log window.

    Signals:
        runRequested: Emitted (with the step number) when "실행" is clicked.
        openResultRequested: Emitted when "결과물 열기" is clicked.
        confirmed: Emitted when the "검토 완료, 다음 단계 진행" button is clicked
            (only present for steps that require explicit confirmation).
    """

    runRequested = Signal(int)
    openResultRequested = Signal(int)
    confirmed = Signal(int)

    def __init__(
        self,
        step_no: int,
        title: str,
        description: str,
        needs_confirm: bool = False,
        extra_widget: Optional[QWidget] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.step_no = step_no
        self._build(title, description, needs_confirm, extra_widget)

    def _build(
        self,
        title: str,
        description: str,
        needs_confirm: bool,
        extra_widget: Optional[QWidget],
    ) -> None:
        root = QVBoxLayout(self)

        header = QLabel(f"<h2>Step {self.step_no}. {title}</h2>")
        root.addWidget(header)
        desc = QLabel(description)
        desc.setWordWrap(True)
        desc.setStyleSheet("color:#555;")
        root.addWidget(desc)

        controls = QHBoxLayout()
        self.run_btn = QPushButton("실행")
        self.run_btn.clicked.connect(lambda: self.runRequested.emit(self.step_no))
        self.open_btn = QPushButton("결과물 열기")
        self.open_btn.clicked.connect(
            lambda: self.openResultRequested.emit(self.step_no)
        )
        self.status_label = QLabel()
        controls.addWidget(self.run_btn)
        controls.addWidget(self.open_btn)
        controls.addStretch(1)
        controls.addWidget(QLabel("상태:"))
        controls.addWidget(self.status_label)
        root.addLayout(controls)

        if extra_widget is not None:
            root.addWidget(extra_widget, stretch=2)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setPlaceholderText("로그가 여기에 표시됩니다.")
        root.addWidget(self.log_view, stretch=1)

        self.confirm_btn: Optional[QPushButton] = None
        if needs_confirm:
            self.confirm_btn = QPushButton("검토 완료, 다음 단계 진행")
            self.confirm_btn.setStyleSheet("font-weight:bold; padding:6px;")
            self.confirm_btn.clicked.connect(
                lambda: self.confirmed.emit(self.step_no)
            )
            root.addWidget(self.confirm_btn)

        self.set_status("pending")

    # -- state --------------------------------------------------------------
    def set_status(self, state: str) -> None:
        """Set the visible status chip (``pending``/``running``/``done``/``failed``)."""
        text, color = _STATUS.get(state, _STATUS["pending"])
        self.status_label.setText(text)
        self.status_label.setStyleSheet(f"color:{color}; font-weight:bold;")
        self.run_btn.setEnabled(state != "running")

    def append_log(self, message: str) -> None:
        """Append one line to the step log."""
        self.log_view.appendPlainText(message)

    def clear_log(self) -> None:
        """Clear the step log."""
        self.log_view.clear()
