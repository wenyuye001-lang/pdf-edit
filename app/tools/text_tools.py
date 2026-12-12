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
        self._create_page: Optional[int] = None
        self._create_start: Optional[fitz.Point] = None
        self._create_rect: Optional[fitz.Rect] = None
        self._create_item: Optional[QGraphicsRectItem] = None

    def activate(self) -> None:
        self.status("添加文字：在页面上单击或拖出一个文本框来写字。"
                    "点已有文字框可拖动移动，拖左右边或四角调整自动换行，按住 Shift 拖四角缩放字号，双击修改。")

    def _clear_create(self) -> None:
        self.view.remove_overlay(self._create_item)
        self._create_item = None
        self._create_page = None
        self._create_start = None
        self._create_rect = None

    def clear_overlays(self) -> None:
        self._clear_create()
        self.boxes.clear()

    def forget_overlays(self) -> None:
        self._create_item = None
        self._create_page = None
        self._create_start = None
        self._create_rect = None
        self.boxes.forget()

    def on_doc_changed(self, pages) -> None:
        self.boxes.on_doc_changed(pages)

    def press(self, index, pt, event) -> None:
        if self.boxes.press(index, pt):
            return
        if self.boxes.sel is not None:
            # 先点空白处取消选中，避免一点就弹出输入框
            self.boxes.clear()
            self.status("已取消选中。在空白处再单击或拖动可以添加新文字。")
            return
        self._create_page = index
        self._create_start = pt
        self._create_rect = None

    def drag(self, index, pt, event) -> None:
        if self.boxes.drag(index, pt, event):
            return
        if self._create_start is not None and self._create_page == index:
            r = fitz.Rect(self._create_start, pt)
            r.normalize()
            if r.width < 10 and r.height < 10:
                return
            self._create_rect = r
            self.view.remove_overlay(self._create_item)
            item = QGraphicsRectItem(qrect(r))
            item.setPen(cosmetic_pen(QColor(0, 120, 215), 1.5, Qt.DashLine))
            item.setBrush(QBrush(QColor(0, 120, 215, 22)))
            self._create_item = self.view.add_overlay(index, item)
            disp = r * self.document.page(index).rotation_matrix
            disp.normalize()
            self.status("拖出文本框宽度：%.0f pt（松开鼠标输入文字）" % disp.width)

    def release(self, index, pt, event) -> None:
        if self.boxes.release(index, pt):
            return
        if self._create_start is None or self._create_page != index:
            return
        start = self._create_start
        dragged = self._create_rect
        self._clear_create()
        self._open_add_dialog(index, start, dragged)

    def _open_add_dialog(self, index: int, start_pt: "fitz.Point", dragged_rect: Optional["fitz.Rect"]) -> None:
        page = self.document.page(index)
        rot = page.rotation_matrix
        if dragged_rect is not None:
            disp_r = dragged_rect * rot
            disp_r.normalize()
            display_pt = fitz.Point(disp_r.x0, disp_r.y0)
            wrap_w = max(textbox.MIN_WRAP_WIDTH, round(disp_r.width, 0))
            default_wrap = wrap_w
        else:
            display_pt = start_pt * rot
            avail = page.rect.width - display_pt.x - 24.0
            if avail < 80.0:
                default_wrap = max(120.0, min(280.0, page.rect.width - 48.0))
                display_pt = fitz.Point(max(24.0, page.rect.width - default_wrap - 24.0), display_pt.y)
            else:
                default_wrap = round(avail, 0)
            wrap_w = None

        s = self.settings
        dlg = TextDialog(
            self.view, "添加文字", font_key=s.text_font_key, size=s.text_size,
            color=s.text_color, bold=s.text_bold, italic=s.text_italic,
            underline=s.text_underline, strikeout=s.text_strikeout,
            align=s.text_align, line_height=s.text_line_height,
            wrap_width=wrap_w, default_wrap_width=default_wrap,
            hint="写好后可拖动文字框移动，拖左右边或四角调整自动换行（按住 Shift 拖四角缩放字号），双击修改。Ctrl+Enter 确定。",
        )
        if dlg.exec_() != TextDialog.Accepted:
            return
        v = dlg.values()
        s.text_font_key, s.text_size, s.text_color = v["spec"].key, v["size"], v["color"]
        s.text_bold, s.text_italic = v["bold"], v["italic"]
        s.text_underline, s.text_strikeout = v["underline"], v["strikeout"]
        s.text_align, s.text_line_height = v["align"], v["line_height"]
        if not v["text"].strip():
            return
        uses_fonts = textbox.uses_embedded_fonts(v["spec"], v["text"], v["bold"], v["italic"])
        result = []
        with self.document.edit("添加文字", pages=[index], uses_fonts=uses_fonts):
            result.append(textbox.add_text_box(
                self.document.page(index), display_pt, v["text"], v["spec"],
                v["bold"], v["italic"], v["size"], v["color"],
                line_height=v["line_height"], align=v["align"],
                underline=v["underline"], strikeout=v["strikeout"],
                wrap_width=v["wrap_width"],
            ))
        if result[0]:
            self.boxes.select(index, result[0])
            self.status("已添加文字。拖动可移动，拖左右边或四角可调整自动换行，按住 Shift 拖四角缩放字号，双击修改。")

    def hover(self, index, pt, event) -> None:
        self.boxes.hover(index, pt)

    def double_click(self, index, pt, event) -> None:
        self._clear_create()
        box = self.boxes.box_at(index, pt)
        if box is not None:
            self.boxes.edit(index, box)
        else:
            self._open_add_dialog(index, pt, None)

    def press_outside(self) -> None:
        self._clear_create()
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
        uses_fonts = textbox.uses_embedded_fonts(v["spec"], v["text"], v["bold"], v["italic"])
        label = "删除文字" if not v["text"].strip() else "修改文字"
        with self.document.edit(label, pages=[index], uses_fonts=uses_fonts):
            text_edit.replace_span(self.document.page(index), span, v["text"], v["spec"],
                                   v["bold"], v["italic"], v["size"], v["color"])
        self.status("已%s。如不满意可以按 Ctrl+Z 撤销。" % label)
