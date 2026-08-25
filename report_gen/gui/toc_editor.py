"""Step-4 table-of-contents editor (tree view with add/delete/move/edit).

Loads the ``this_toc.json`` produced by Step 4 into an editable tree so the user
can rename, reorder, add/remove sections and change each section's ``status``
before confirming.  :meth:`to_toc` serializes the edited tree back to the same
JSON shape.
"""

from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

_COLUMNS = ["제목", "id", "status", "올해 슬라이드", "작년참조", "note"]
# Extra per-item payload keys stored on the item via setData.
_ROLE = Qt.ItemDataRole.UserRole


class TocEditor(QWidget):
    """Editable tree widget for the this-year table of contents."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(len(_COLUMNS))
        self.tree.setHeaderLabels(_COLUMNS)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.SelectedClicked
        )
        root.addWidget(self.tree)

        buttons = QHBoxLayout()
        for label, handler in (
            ("하위 추가", self.add_child),
            ("형제 추가", self.add_sibling),
            ("삭제", self.remove_selected),
            ("위로", lambda: self.move_selected(-1)),
            ("아래로", lambda: self.move_selected(1)),
        ):
            btn = QPushButton(label)
            btn.clicked.connect(handler)
            buttons.addWidget(btn)
        buttons.addStretch(1)
        root.addLayout(buttons)

    # -- (de)serialization --------------------------------------------------
    def load_toc(self, toc: dict[str, Any]) -> None:
        """Populate the tree from a TOC dict (``{"toc": [...]}``)."""
        self.tree.clear()
        for node in toc.get("toc", []):
            self.tree.addTopLevelItem(self._make_item(node))
        self.tree.expandAll()

    def _make_item(self, node: dict[str, Any]) -> QTreeWidgetItem:
        item = QTreeWidgetItem(
            [
                str(node.get("title", "")),
                str(node.get("id", "")),
                str(node.get("status", "")),
                ", ".join(node.get("source_this_year_slides", []) or []),
                str(node.get("last_year_reference", "") or ""),
                str(node.get("note", "") or ""),
            ]
        )
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
        for child in node.get("children", []) or []:
            item.addChild(self._make_item(child))
        return item

    def to_toc(self) -> dict[str, Any]:
        """Serialize the edited tree back into a TOC dict."""
        toc = []
        for i in range(self.tree.topLevelItemCount()):
            toc.append(self._item_to_node(self.tree.topLevelItem(i)))
        return {"toc": toc}

    def _item_to_node(self, item: QTreeWidgetItem) -> dict[str, Any]:
        slides = [s.strip() for s in item.text(3).split(",") if s.strip()]
        node: dict[str, Any] = {
            "title": item.text(0),
            "id": item.text(1),
            "status": item.text(2),
            "source_this_year_slides": slides,
            "last_year_reference": item.text(4),
            "note": item.text(5),
        }
        children = [self._item_to_node(item.child(j)) for j in range(item.childCount())]
        if children:
            node["children"] = children
        return node

    # -- editing ------------------------------------------------------------
    def add_child(self) -> None:
        """Add a new empty child under the selected item (or a new top node)."""
        new = QTreeWidgetItem(["새 섹션", "S-new", "new", "", "", ""])
        new.setFlags(new.flags() | Qt.ItemFlag.ItemIsEditable)
        current = self.tree.currentItem()
        if current is None:
            self.tree.addTopLevelItem(new)
        else:
            current.addChild(new)
            current.setExpanded(True)

    def add_sibling(self) -> None:
        """Add a new empty sibling after the selected item."""
        new = QTreeWidgetItem(["새 섹션", "S-new", "new", "", "", ""])
        new.setFlags(new.flags() | Qt.ItemFlag.ItemIsEditable)
        current = self.tree.currentItem()
        parent = current.parent() if current else None
        if parent is None:
            idx = (
                self.tree.indexOfTopLevelItem(current) + 1
                if current
                else self.tree.topLevelItemCount()
            )
            self.tree.insertTopLevelItem(idx, new)
        else:
            parent.insertChild(parent.indexOfChild(current) + 1, new)

    def remove_selected(self) -> None:
        """Remove the selected item."""
        current = self.tree.currentItem()
        if current is None:
            return
        parent = current.parent()
        if parent is None:
            self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(current))
        else:
            parent.removeChild(current)

    def move_selected(self, delta: int) -> None:
        """Move the selected item up (``delta=-1``) or down (``delta=+1``)."""
        current = self.tree.currentItem()
        if current is None:
            return
        parent = current.parent()
        if parent is None:
            idx = self.tree.indexOfTopLevelItem(current)
            new_idx = idx + delta
            if 0 <= new_idx < self.tree.topLevelItemCount():
                self.tree.takeTopLevelItem(idx)
                self.tree.insertTopLevelItem(new_idx, current)
                self.tree.setCurrentItem(current)
        else:
            idx = parent.indexOfChild(current)
            new_idx = idx + delta
            if 0 <= new_idx < parent.childCount():
                parent.takeChild(idx)
                parent.insertChild(new_idx, current)
                self.tree.setCurrentItem(current)
