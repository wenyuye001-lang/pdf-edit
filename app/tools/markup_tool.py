"""高亮、下划线、删除线、波浪线：拖动选中文字后松开鼠标即添加。"""
from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor

from app.ops import annots
from app.tools.base import TextSelector, Tool, qcolor

NAMES = {"highlight": "高亮", "underline": "下划线", "strikeout": "删除线", "squiggly": "波浪线"}


class MarkupTool(Tool):
    cursor = Qt.IBeamCursor

    def __init__(self, ctx, kind: str):
        super().__init__(ctx)
        self.kind = kind
        self.name = kind
        self.selector = TextSelector(self, QColor(0, 120, 215, 70))

    def _color(self):
        return self.settings.highlight_color if self.kind == "highlight" else self.settings.color

    def activate(self) -> None:
        self.status("%s：按住鼠标拖过要标记的文字。" % NAMES[self.kind])

    def clear_overlays(self) -> None:
        self.selector.clear()

    def forget_overlays(self) -> None:
        self.selector.forget()

    def on_doc_changed(self, pages) -> None:
        self.selector.invalidate()

    def press(self, index, pt, event) -> None:
        self.selector.color = qcolor(self._color(), 90)
        self.selector.begin(index, pt)
        if not self.selector.words:
            self.status("这一页没有文字层（可能是扫描件），可以用画笔或矩形来标记。")

    def drag(self, index, pt, event) -> None:
        self.selector.update(pt)

    def release(self, index, pt, event) -> None:
        self.selector.update(pt)
        rects = self.selector.rects()
        page_index = self.selector.page
        self.selector.clear()
        if not rects or page_index is None:
            return
        with self.document.edit("添加%s" % NAMES[self.kind], pages=[page_index]):
            annots.add_markup(self.document.page(page_index), self.kind, rects, self._color())
