"""选择工具：选中文字并复制；点选批注、文字框后可以移动、删除、改颜色、改内容。另有手型工具。"""
from __future__ import annotations

from typing import Optional, Tuple

import fitz
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QBrush, QColor, QKeySequence
from PyQt5.QtWidgets import QColorDialog, QGraphicsRectItem, QMenu

from app.dialogs.annot_dialog import AnnotContentDialog
from app.ops import annots
from app.page_view import qrect
from app.tools.base import TextSelector, Tool, cosmetic_pen, qcolor
from app.tools.textbox_ctl import TextBoxController

MOVABLE = ("Square", "Circle", "Text", "FreeText", "Stamp", "FileAttachment")


class HandTool(Tool):
    name = "hand"
    cursor = Qt.OpenHandCursor
    hand = True


class SelectTool(Tool):
    name = "select"
    cursor = Qt.IBeamCursor

    def __init__(self, ctx):
        super().__init__(ctx)
        self.selector = TextSelector(self, QColor(0, 120, 215, 70))
        self.sel_annot: Optional[Tuple[int, int]] = None  # (页码, xref)
        self._annot_box: Optional[QGraphicsRectItem] = None
        self._move_start: Optional[fitz.Point] = None
        self._move_rect: Optional[fitz.Rect] = None
        self._moved = False
        self.boxes = TextBoxController(self)

    # ---------- 覆盖层 ----------

    def clear_overlays(self) -> None:
        self.selector.clear()
        self._clear_annot()
        self.boxes.clear()

    def forget_overlays(self) -> None:
        self.boxes.forget()
        self.selector.forget()
        self._annot_box = None
        self.sel_annot = None
        self._move_start = None

    def on_doc_changed(self, pages) -> None:
        self.selector.invalidate()
        self.boxes.on_doc_changed(pages)
        if pages is None:
            return
        self.selector.clear()
        if self.sel_annot is not None:
            index, xref = self.sel_annot
            page = self.document.page(index)
            annot = annots.find_annot(page, xref)
            if annot is None:
                self._clear_annot()
            else:
                self._show_annot_box(index, annot.rect)

    def _clear_annot(self) -> None:
        self.view.remove_overlay(self._annot_box)
        self._annot_box = None
        self.sel_annot = None
        self._move_start = None

    def _show_annot_box(self, index: int, rect: "fitz.Rect") -> None:
        self.view.remove_overlay(self._annot_box)
        box = QGraphicsRectItem(qrect(rect))
        box.setPen(cosmetic_pen(QColor(0, 120, 215), 1.5, Qt.DashLine))
        box.setBrush(QBrush(QColor(0, 120, 215, 25)))
        self._annot_box = self.view.add_overlay(index, box)

    def _selected_annot(self):
        """返回 (页面, 批注)。页面对象要一直持有，批注只通过弱引用指向页面。"""
        if self.sel_annot is None:
            return None, None
        index, xref = self.sel_annot
        page = self.document.page(index)
        return page, annots.find_annot(page, xref)

    # ---------- 鼠标 ----------

    def press(self, index, pt, event) -> None:
        page = self.document.page(index)
        annot = annots.annot_at(page, pt)
        # 文字框（“添加文字”写的）：可移动的批注盖在它上面时优先选批注
        if annot is None or annot.type[1] not in MOVABLE or self.boxes.handle_at(index, pt) is not None:
            if self.boxes.press(index, pt):
                self.selector.clear()
                self._clear_annot()
                return
        self.boxes.clear()
        if annot is not None:
            self.selector.clear()
            self.sel_annot = (index, annot.xref)
            self._show_annot_box(index, annot.rect)
            self.status("已选中%s。按 Delete 删除，右键可改颜色%s。" % (
                annots.annot_kind(annot), "，拖动可移动" if annot.type[1] in MOVABLE else ""))
            if annot.type[1] in MOVABLE:
                self._move_start = pt
                self._move_rect = fitz.Rect(annot.rect)
                self._moved = False
            else:
                # 高亮等批注盖在文字上：拖动时改为选择文字
                self.selector.begin(index, pt)
            return
        self._clear_annot()
        self.selector.begin(index, pt)

    def drag(self, index, pt, event) -> None:
        if self.boxes.drag(index, pt, event):
            return
        if self._move_start is not None and self.sel_annot and self.sel_annot[0] == index:
            dx, dy = pt.x - self._move_start.x, pt.y - self._move_start.y
            if abs(dx) + abs(dy) > 1:
                self._moved = True
            self._show_annot_box(index, self._move_rect + (dx, dy, dx, dy))
            return
        if self.sel_annot is not None and self.selector.start is not None:
            s = self.selector.start
            if abs(pt.x - s.x) + abs(pt.y - s.y) > 3:
                self.view.remove_overlay(self._annot_box)
                self._annot_box = None
                self.sel_annot = None
        self.selector.update(pt)

    def release(self, index, pt, event) -> None:
        if self.boxes.release(index, pt):
            return
        if self._move_start is not None and self.sel_annot and self._moved:
            dx, dy = pt.x - self._move_start.x, pt.y - self._move_start.y
            xref = self.sel_annot[1]
            new_rect = self._move_rect + (dx, dy, dx, dy)
            self._move_start = None
            with self.document.edit("移动批注", pages=[index]):
                page = self.document.page(index)
                annot = annots.find_annot(page, xref)
                if annot is not None:
                    annot.set_rect(new_rect)
                    annot.update()
            return
        self._move_start = None
        if self.selector.selected:
            self.status("已选中文字，按 Ctrl+C 复制，右键可以高亮。")

    def hover(self, index, pt, event) -> None:
        self.boxes.hover(index, pt)

    def double_click(self, index, pt, event) -> None:
        page = self.document.page(index)
        annot = annots.annot_at(page, pt)
        box = self.boxes.box_at(index, pt)
        if box is not None and (annot is None or annot.type[1] not in MOVABLE):
            self.boxes.edit(index, box)
            return
        if annot is not None and annot.type[1] in ("Text", "FreeText"):
            self.sel_annot = (index, annot.xref)
            self._edit_content()
        else:
            self.press(index, pt, event)

    def press_outside(self) -> None:
        self.clear_overlays()

    def key(self, event) -> bool:
        if self.boxes.key(event):
            return True
        if event.matches(QKeySequence.Copy):
            return self.copy()
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.sel_annot is not None:
            self.delete_annot()
            return True
        if event.key() == Qt.Key_Escape:
            self.clear_overlays()
            return True
        return False

    def copy(self) -> bool:
        if self.selector.copy():
            self.status("已复制所选文字。")
            return True
        return False

    # ---------- 操作 ----------

    def delete_annot(self) -> None:
        if self.sel_annot is None:
            return
        index, xref = self.sel_annot
        self._clear_annot()
        with self.document.edit("删除批注", pages=[index]):
            page = self.document.page(index)
            annot = annots.find_annot(page, xref)
            if annot is not None:
                page.delete_annot(annot)
        self.status("已删除批注。")

    def _change_color(self) -> None:
        page, annot = self._selected_annot()
        if annot is None:
            return
        stroke = annot.colors.get("stroke") or (1, 0, 0)
        q = QColorDialog.getColor(qcolor(stroke), self.view, "批注颜色")
        if not q.isValid():
            return
        index, xref = self.sel_annot
        with self.document.edit("修改批注颜色", pages=[index]):
            page = self.document.page(index)
            a = annots.find_annot(page, xref)
            annots.set_annot_color(a, (q.redF(), q.greenF(), q.blueF()))

    def _edit_content(self) -> None:
        page, annot = self._selected_annot()
        if annot is None:
            return
        data = annots.get_annot_content(annot)
        kind_name = annots.annot_kind(annot)
        dlg = AnnotContentDialog(
            self.view,
            title="编辑批注内容（%s）" % kind_name,
            text=data["text"],
            html=data["html"],
            annot_title=data["title"],
            color=data["color"],
            fill_color=data["fill_color"],
            fontsize=data["fontsize"],
            align=data["align"],
            is_freetext=data["is_freetext"],
            hint="可调整字体、字号、颜色、加粗/斜体/下划线/删除线、对齐方式、行距和列表，格式会随批注一起保存。",
        )
        if dlg.exec_() != AnnotContentDialog.Accepted:
            return
        v = dlg.values()
        index, xref = self.sel_annot
        with self.document.edit("编辑批注内容", pages=[index]):
            page = self.document.page(index)
            a = annots.find_annot(page, xref)
            if a is not None:
                annots.set_annot_content(
                    a,
                    text=v["text"],
                    html=v["html"],
                    title=v["title"],
                    color=v["color"],
                    fill_color=v["fill_color"] if data["is_freetext"] else ...,
                    fontsize=v["fontsize"] if data["is_freetext"] else None,
                    align=v["align"] if data["is_freetext"] else None,
                )
        self.status("已保存批注内容与格式。如不满意可以按 Ctrl+Z 撤销。")

    def _markup_selection(self, kind: str) -> None:
        index = self.selector.page
        rects = self.selector.rects()
        if index is None or not rects:
            return
        color = self.settings.highlight_color if kind == "highlight" else self.settings.color
        self.selector.clear()
        with self.document.edit("添加标记", pages=[index]):
            annots.add_markup(self.document.page(index), kind, rects, color)

    def context_menu(self, index, pt, global_pos) -> None:
        menu = QMenu(self.view)
        page = self.document.page(index)
        annot = annots.annot_at(page, pt)
        if (annot is None or annot.type[1] not in MOVABLE) and self.boxes.add_menu_actions(menu, index, pt):
            self._clear_annot()
            self.selector.clear()
        elif annot is not None:
            self.boxes.clear()
            self.sel_annot = (index, annot.xref)
            self._show_annot_box(index, annot.rect)
            menu.addAction("删除%s" % annots.annot_kind(annot), self.delete_annot)
            menu.addAction("修改颜色…", self._change_color)
            if annot.type[1] in ("Text", "FreeText", "Square", "Circle", "Ink", "Line",
                                 "Highlight", "Underline", "StrikeOut", "Squiggly"):
                menu.addAction("编辑附带的说明文字…", self._edit_content)
        elif self.selector.selected:
            menu.addAction("复制", self.copy)
            menu.addSeparator()
            menu.addAction("高亮", lambda: self._markup_selection("highlight"))
            menu.addAction("下划线", lambda: self._markup_selection("underline"))
            menu.addAction("删除线", lambda: self._markup_selection("strikeout"))
        else:
            for act in self.ctx.page_context_actions():
                menu.addAction(act)
        if not menu.isEmpty():
            menu.exec_(global_pos)
