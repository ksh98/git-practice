"""Step-5/6 section list: per-section status, verify summary, regenerate."""

from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

_STATUS_ICON = {
    "pending": "⏳ 대기",
    "running": "⚙️ 생성중",
    "done": "✅ 완료",
    "failed": "❌ 실패",
}
_COLUMNS = ["섹션", "상태", "검증", "재생성", "보기"]


class SectionList(QWidget):
    """Table of leaf sections with per-row status/verify and action buttons.

    Signals:
        regenerateRequested: Emitted with a section id to re-run Step 5 for it.
        viewRequested: Emitted with a section id to open its draft/verify file.
    """

    regenerateRequested = Signal(str)
    viewRequested = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        from PySide6.QtWidgets import QVBoxLayout

        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, len(_COLUMNS))
        self.table.setHorizontalHeaderLabels(_COLUMNS)
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        self.table.verticalHeader().setVisible(False)
        layout.addWidget(self.table)
        self._row_by_id: dict[str, int] = {}

    def set_sections(self, sections: list[dict[str, Any]]) -> None:
        """Populate the table from a list of ``{id, title, path?}`` dicts."""
        self.table.setRowCount(0)
        self._row_by_id.clear()
        for section in sections:
            sid = section.get("id", "")
            title = section.get("title", "")
            row = self.table.rowCount()
            self.table.insertRow(row)
            self._row_by_id[sid] = row
            self.table.setItem(row, 0, QTableWidgetItem(f"{sid}  {title}"))
            self.table.setItem(row, 1, QTableWidgetItem(_STATUS_ICON["pending"]))
            self.table.setItem(row, 2, QTableWidgetItem("-"))

            regen = QPushButton("재생성")
            regen.clicked.connect(lambda _=False, s=sid: self.regenerateRequested.emit(s))
            self.table.setCellWidget(row, 3, regen)

            view = QPushButton("보기")
            view.clicked.connect(lambda _=False, s=sid: self.viewRequested.emit(s))
            self.table.setCellWidget(row, 4, view)

    def set_status(self, section_id: str, state: str) -> None:
        """Update the status cell for one section."""
        row = self._row_by_id.get(section_id)
        if row is None:
            return
        self.table.setItem(row, 1, QTableWidgetItem(_STATUS_ICON.get(state, state)))

    def set_verify(self, section_id: str, issue_count: int) -> None:
        """Update the verification-summary cell for one section."""
        row = self._row_by_id.get(section_id)
        if row is None:
            return
        text = "문제 없음" if issue_count == 0 else f"⚠ {issue_count}개 이슈"
        item = QTableWidgetItem(text)
        if issue_count > 0:
            from PySide6.QtGui import QBrush, QColor

            item.setForeground(QBrush(QColor("#c62828")))
        self.table.setItem(row, 2, item)

    def section_ids(self) -> list[str]:
        """Return the section ids currently shown, in row order."""
        return sorted(self._row_by_id, key=lambda s: self._row_by_id[s])
