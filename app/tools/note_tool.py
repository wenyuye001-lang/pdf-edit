"""便签：点一下，输入内容。"""
from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QInputDialog

from app.ops import annots
from app.tools.base import Tool


class NoteTool(Tool):
    name = "note"
    cursor = Qt.PointingHandCursor

    def activate(self) -> None:
        self.status("便签：在要加备注的地方点一下。")

    def press(self, index, pt, event) -> None:
        text, ok = QInputDialog.getMultiLineText(self.view, "添加便签", "便签内容：")
        if not ok or not text.strip():
            return
        with self.document.edit("添加便签", pages=[index]):
            annots.add_note(self.document.page(index), pt, text)
