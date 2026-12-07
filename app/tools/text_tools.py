"""添加文字、修改原有文字。"""
from __future__ import annotations

from typing import Dict, List, Optional

import fitz
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QBrush, QColor, QPainterPath
from PyQt5.QtWidgets import QGraphicsPathItem, QGraphicsRectItem, QMenu

from app import fonts
from app.dialogs.text_dialog import TextDialog
from app.ops import text_edit, textbox
from app.page_view import qrect
from app.tools.base import Tool, cosmetic_pen
from app.tools.textbox_ctl import TextBoxController


class AddTextTool(Tool):
    name = "add_text"
    cursor = Qt.IBeamCursor

    def __init__(self, ctx):
        super().__init__(ctx)
        self.boxes = TextBoxController(self)

    def activate(self) -> None:
        self.status("添加文字：在要写字的位置点一下（点的位置是文字左上角）。"
                    "点已有的文字框可以拖动、拖四角缩放、双击修改、按 Delete 删除。")

    def clear_overlays(self) -> None:
        self.boxes.clear()

    def forget_overlays(self) -> None:
        self.boxes.forget()

    def on_doc_changed(self, pages) -> None:
        self.boxes.on_doc_changed(pages)

    def press(self, index, pt, event) -> None:
        if self.boxes.press(index, pt):
            return
        if self.boxes.sel is not None:
            # 先点空白处取消选中，避免一点就弹出输入框
            self.boxes.clear()
            self.status("已取消选中。在空白处再点一下可以添加新文字。")
            return
        s = self.settings
        dlg = TextDialog(self.view, "添加文字", font_key=s.text_font_key, size=s.text_size,
                         color=s.text_color, bold=s.text_bold, italic=s.text_italic,
                         hint="写好后可以拖动文字框移动、拖四角放大缩小、双击修改、按 Delete 删除。Ctrl+Enter 确定。")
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
        result = []
        with self.document.edit("添加文字", pages=[index], uses_fonts=uses_fonts):
            result.append(textbox.add_text_box(self.document.page(index), display_pt, v["text"], v["spec"],
                                               v["bold"], v["italic"], v["size"], v["color"]))
        if result[0]:
            self.boxes.select(index, result[0])
            self.status("已添加文字。拖动可移动，拖四个角可放大缩小，双击修改文字，按 Delete 删除。")

    def drag(self, index, pt, event) -> None:
        self.boxes.drag(index, pt)

    def release(self, index, pt, event) -> None:
        self.boxes.release(index, pt)

    def hover(self, index, pt, event) -> None:
        self.boxes.hover(index, pt)

    def double_click(self, index, pt, event) -> None:
        box = self.boxes.box_at(index, pt)
        if box is not None:
            self.boxes.edit(index, box)
        else:
            self.press(index, pt, event)

    def press_outside(self) -> None:
        self.boxes.clear()

    def key(self, event) -> bool:
        return self.boxes.key(event)

    def context_menu(self, index, pt, global_pos) -> None:
        menu = QMenu(self.view)
        if self.boxes.add_menu_actions(menu, index, pt):
            menu.exec_(global_pos)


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
        self.boxes = TextBoxController(self)

    def activate(self) -> None:
        self.status("修改文字：鼠标移到文字上会显示可编辑的文字段，点击即可修改。")

    def spans(self, index: int) -> List[text_edit.Span]:
        if index not in self._spans:
            self._spans[index] = text_edit.list_spans(self.document.page(index))
        return self._spans[index]

    def clear_overlays(self) -> None:
        self.view.remove_overlay(self._outline)
        self.view.remove_overlay(self._hover)
        self.boxes.clear()
        self.forget_overlays()

    def forget_overlays(self) -> None:
        self.boxes.forget()
        self._outline = None
        self._outline_page = None
        self._hover = None
        self._hover_span = None

    def on_doc_changed(self, pages) -> None:
        self._spans.clear()
        self.boxes.on_doc_changed(pages)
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
        # 用“添加文字”加的文字框整体修改
        target = self.boxes.box_at(index, pt) or text_edit.span_at(self.spans(index), pt)
        key = (index, target.xref) if isinstance(target, textbox.TextBox) else target
        if key == self._hover_span:
            return
        self.view.remove_overlay(self._hover)
        self._hover = None
        self._hover_span = key
        if target is not None:
            item = QGraphicsRectItem(qrect(target.rect if isinstance(target, textbox.TextBox) else target.bbox))
            item.setPen(cosmetic_pen(QColor(0, 120, 215), 1.5))
            item.setBrush(QBrush(QColor(0, 120, 215, 30)))
            self._hover = self.view.add_overlay(index, item)

    def press(self, index, pt, event) -> None:
        box = self.boxes.box_at(index, pt)
        if box is not None:
            self.boxes.edit(index, box)
            self.boxes.clear()
            return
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
