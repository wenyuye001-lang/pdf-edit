"""便签：点一下，在带格式工具栏的编辑框里输入内容。"""
from __future__ import annotations

from PyQt5.QtCore import Qt

from app.dialogs.annot_dialog import AnnotContentDialog
from app.ops import annots
from app.tools.base import Tool


class NoteTool(Tool):
    name = "note"
    cursor = Qt.PointingHandCursor

    def activate(self) -> None:
        self.status("便签：在要加备注的地方点一下。")

    def press(self, index, pt, event) -> None:
        dlg = AnnotContentDialog(
            self.view,
            title="添加便签",
            color=(1.0, 0.85, 0.0),
            hint="输入便签内容，可用上方工具栏调整字体、字号、颜色、加粗、斜体、对齐、行距和列表。",
        )
        if dlg.exec_() != AnnotContentDialog.Accepted:
            return
        v = dlg.values()
        if not v["text"].strip():
            return
        with self.document.edit("添加便签", pages=[index]):
            annots.add_note(
                self.document.page(index),
                pt,
                v["text"],
                color=v["color"],
                html=v["html"],
                title=v["title"],
            )
        self.status("已添加便签。用“选择”工具双击便签可随时修改内容和格式。")
