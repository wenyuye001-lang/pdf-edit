"""添加文字、修改原有文字。"""
from __future__ import annotations

from typing import Dict, List, Optional

import fitz
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QBrush, QColor, QPainterPath
from PyQt5.QtWidgets import QGraphicsPathItem, QGraphicsRectItem

from app import fonts
from app.dialogs.text_dialog import TextDialog
from app.ops import text_edit
from app.page_view import qrect
from app.tools.base import Tool, cosmetic_pen


class AddTextTool(Tool):
    name = "add_text"
    cursor = Qt.IBeamCursor

    def activate(self) -> None:
        self.status("添加文字：在要写字的位置点一下（点的位置是文字左上角）。")

    def press(self, index, pt, event) -> None:
        s = self.settings
        dlg = TextDialog(self.view, "添加文字", font_key=s.text_font_key, size=s.text_size,
                         color=s.text_color, bold=s.text_bold, italic=s.text_italic,
                         hint="文字会直接写进页面内容。写好后可以用“修改文字”工具再改。Ctrl+Enter 确定。")
        if dlg.exec_() != TextDialog.Accepted:
            return
        v = dlg.values()
        s.text_font_key, s.text_size, s.text_color = v["spec"].key, v["size"], v["color"]
        s.text_bold, s.text_italic = v["bold"], v["italic"]
        if not v["text"].strip():
            return
        page = self.document.page(index)
        display_pt = pt * page.rotation_matrix
        uses_fonts = fonts.pick_font_for_text(v["spec"], v["text"]).kind != "base14"
        with self.document.edit("添加文字", pages=[index], uses_fonts=uses_fonts):
            text_edit.add_text(self.document.page(index), display_pt, v["text"], v["spec"],
                               v["bold"], v["italic"], v["size"], v["color"])


class EditTextTool(Tool):
    name = "edit_text"
    cursor = Qt.PointingHandCursor

    def __init__(self, ctx):
        super().__init__(ctx)
        self._spans: Dict[int, List[text_edit.Span]] = {}
        self._outline_page: Optional[int] = None
        self._outline: Optional[QGraphicsPathItem] = None
        self._hover: Optional[QGraphicsRectItem] = None
        self._hover_span = None

    def activate(self) -> None:
        self.status("修改文字：鼠标移到文字上会显示可编辑的文字段，点击即可修改。")

    def spans(self, index: int) -> List[text_edit.Span]:
        if index not in self._spans:
            self._spans[index] = text_edit.list_spans(self.document.page(index))
        return self._spans[index]

    def clear_overlays(self) -> None:
        self.view.remove_overlay(self._outline)
        self.view.remove_overlay(self._hover)
        self.forget_overlays()

    def forget_overlays(self) -> None:
        self._outline = None
        self._outline_page = None
        self._hover = None
        self._hover_span = None

    def on_doc_changed(self, pages) -> None:
        self._spans.clear()
        if pages is not None:
            self.clear_overlays()

    def _show_outline(self, index: int) -> None:
        if self._outline_page == index:
            return
        self.view.remove_overlay(self._outline)
        path = QPainterPath()
        for s in self.spans(index):
            path.addRect(qrect(s.bbox))
        item = QGraphicsPathItem(path)
        item.setPen(cosmetic_pen(QColor(0, 120, 215, 90), 1, Qt.DotLine))
        self._outline = self.view.add_overlay(index, item)
        self._outline_page = index
        if not self.spans(index):
            self.status("这一页没有文字层（可能是扫描件），无法直接修改文字。")

    def hover(self, index, pt, event) -> None:
        if index is None:
            return
        self._show_outline(index)
        span = text_edit.span_at(self.spans(index), pt)
        if span is self._hover_span:
            return
        self.view.remove_overlay(self._hover)
        self._hover = None
        self._hover_span = span
        if span is not None:
            item = QGraphicsRectItem(qrect(span.bbox))
            item.setPen(cosmetic_pen(QColor(0, 120, 215), 1.5))
            item.setBrush(QBrush(QColor(0, 120, 215, 30)))
            self._hover = self.view.add_overlay(index, item)

    def press(self, index, pt, event) -> None:
        span = text_edit.span_at(self.spans(index), pt)
        if span is None:
            self.status("这里没有可编辑的文字。")
            return
        spec, bold, italic = fonts.match_font(span.font, span.flags, span.text)
        hint = ("原字体：%s，已匹配为「%s」。只修改这一段文字，不会重新排版整段；"
                "清空内容表示删除这段文字。" % (span.font or "未知", spec.label))
        dlg = TextDialog(self.view, "修改文字", text=span.text, font_key=spec.key,
                         size=round(span.size, 1), color=span.color, bold=bold, italic=italic,
                         single_line=True, hint=hint)
        if dlg.exec_() != TextDialog.Accepted:
            return
        v = dlg.values()
        unchanged = (v["text"] == span.text and v["spec"].key == spec.key and abs(v["size"] - round(span.size, 1)) < 0.05
                     and tuple(v["color"]) == tuple(span.color) and v["bold"] == bold and v["italic"] == italic)
        if unchanged:
            return
        uses_fonts = fonts.pick_font_for_text(v["spec"], v["text"]).kind != "base14"
        label = "删除文字" if not v["text"].strip() else "修改文字"
        with self.document.edit(label, pages=[index], uses_fonts=uses_fonts):
            text_edit.replace_span(self.document.page(index), span, v["text"], v["spec"],
                                   v["bold"], v["italic"], v["size"], v["color"])
        self.status("已%s。如不满意可以按 Ctrl+Z 撤销。" % label)
