"""文字框的选中、移动、缩放、修改、删除。“选择”“添加文字”“修改文字”三个工具共用。

选中后显示虚线框和四个角的小方块：拖动框内移动，拖动小方块等比放大缩小，
双击或右键“修改文字”改内容，Delete 删除，方向键微调位置（Shift 加大步长）。
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import fitz
from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QBrush, QColor
from PyQt5.QtWidgets import QGraphicsItem, QGraphicsRectItem

from app import fonts
from app.dialogs.text_dialog import TextDialog
from app.ops import textbox
from app.ops.textbox import TextBox
from app.page_view import qrect
from app.tools.base import cosmetic_pen

HANDLE_PX = 8  # 角上小方块的大小（屏幕像素）
SELECTED_TIP = "已选中文字框：拖动可移动，拖四个角可放大缩小，双击修改文字，按 Delete 删除。"


class TextBoxController:
    def __init__(self, tool):
        self.tool = tool
        self.sel: Optional[Tuple[int, int]] = None  # (页码, 对象编号)
        self._cache: Dict[int, List[TextBox]] = {}
        self._items: List[QGraphicsItem] = []
        self._mode: Optional[str] = None  # move / resize
        self._start: Optional[fitz.Point] = None
        self._anchor: Optional[fitz.Point] = None
        self._corner: Optional[fitz.Point] = None
        self._new_rect: Optional[fitz.Rect] = None
        self._cursor_set = False

    @property
    def view(self):
        return self.tool.view

    @property
    def document(self):
        return self.tool.document

    # ---------- 查找 ----------

    def boxes(self, index: int) -> List[TextBox]:
        if index not in self._cache:
            self._cache[index] = textbox.list_boxes(self.document.page(index))
        return self._cache[index]

    def box_at(self, index: int, pt: "fitz.Point") -> Optional[TextBox]:
        return textbox.box_at(self.boxes(index), pt)

    def selected(self) -> Optional[TextBox]:
        if self.sel is None:
            return None
        index, xref = self.sel
        for b in self.boxes(index):
            if b.xref == xref:
                return b
        return None

    @property
    def busy(self) -> bool:
        """正在拖动（移动或缩放）选中的文字框。"""
        return self._mode is not None

    def _tolerance(self) -> float:
        return (HANDLE_PX / 2 + 3) / max(self.view.zoom, 0.01)

    def _corners(self, rect: "fitz.Rect") -> List[fitz.Point]:
        return [rect.tl, rect.tr, rect.br, rect.bl]

    def handle_at(self, index: int, pt: "fitz.Point") -> Optional[int]:
        box = self.selected()
        if box is None or self.sel[0] != index:
            return None
        tol = self._tolerance()
        for i, c in enumerate(self._corners(box.rect)):
            if abs(pt.x - c.x) <= tol and abs(pt.y - c.y) <= tol:
                return i
        return None

    # ---------- 覆盖层 ----------

    def _draw(self, index: int, rect: "fitz.Rect") -> None:
        self._remove_items()
        frame = QGraphicsRectItem(qrect(rect))
        frame.setPen(cosmetic_pen(QColor(0, 120, 215), 1.5, Qt.DashLine))
        frame.setBrush(QBrush(QColor(0, 120, 215, 20)))
        self._items.append(self.view.add_overlay(index, frame))
        half = HANDLE_PX / 2
        for c in self._corners(rect):
            h = QGraphicsRectItem(QRectF(-half, -half, HANDLE_PX, HANDLE_PX))
            h.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)  # 缩放页面时大小不变
            h.setPen(cosmetic_pen(QColor(0, 120, 215), 1))
            h.setBrush(QBrush(Qt.white))
            self.view.add_overlay(index, h)
            h.setPos(c.x, c.y)
            self._items.append(h)

    def _remove_items(self) -> None:
        for it in self._items:
            self.view.remove_overlay(it)
        self._items = []

    def select(self, index: int, xref: int) -> None:
        self.sel = (index, xref)
        box = self.selected()
        if box is None:
            self.clear()
            return
        self._draw(index, box.rect)

    def clear(self) -> None:
        self._remove_items()
        self.sel = None
        self._mode = None

    def forget(self) -> None:
        self._items = []
        self.sel = None
        self._mode = None
        self._cache.clear()

    def on_doc_changed(self, pages) -> None:
        self._cache.clear()
        if self.sel is None:
            return
        if pages is None:  # 撤销、重做、页面增删后页码和对象编号都可能变了
            self.clear()
            return
        self.select(*self.sel)

    # ---------- 鼠标 ----------

    def press(self, index: int, pt: "fitz.Point") -> bool:
        """处理点击，返回 True 表示点在文字框上（已选中）。"""
        corner = self.handle_at(index, pt)
        box = self.selected() if corner is not None else self.box_at(index, pt)
        if box is None:
            return False
        if self.sel != (index, box.xref):
            self.select(index, box.xref)
            self.tool.status(SELECTED_TIP)
        self._start = pt
        self._new_rect = None
        if corner is not None:
            corners = self._corners(box.rect)
            self._mode = "resize"
            self._corner = corners[corner]
            self._anchor = corners[(corner + 2) % 4]
        else:
            self._mode = "move"
        return True

    def drag(self, index: int, pt: "fitz.Point") -> bool:
        if self._mode is None:
            return False
        box = self.selected()
        if box is None or self.sel[0] != index:
            return True
        r = box.rect
        if self._mode == "move":
            dx, dy = pt.x - self._start.x, pt.y - self._start.y
            if self._new_rect is None and abs(dx) + abs(dy) < 2:
                return True
            self._new_rect = r + (dx, dy, dx, dy)
        else:
            a, c = self._anchor, self._corner
            vx, vy = c.x - a.x, c.y - a.y
            length2 = vx * vx + vy * vy
            if length2 <= 0:
                return True
            s = ((pt.x - a.x) * vx + (pt.y - a.y) * vy) / length2
            s = max(textbox.MIN_SIZE / box.size, min(s, textbox.MAX_SIZE / box.size))
            new = fitz.Rect(a, fitz.Point(a.x + vx * s, a.y + vy * s))
            new.normalize()
            self._new_rect = new
            self.tool.status("字号：%.1f" % (box.size * s))
        self._draw(index, self._new_rect)
        return True

    def release(self, index: int, pt: "fitz.Point") -> bool:
        if self._mode is None:
            return False
        mode, new_rect = self._mode, self._new_rect
        self._mode = None
        self._new_rect = None
        box = self.selected()
        if box is None or new_rect is None:
            return True
        label = "移动文字" if mode == "move" else "缩放文字"
        self._commit(label, index, lambda page: textbox.set_box_rect(page, box, new_rect))
        return True

    def hover(self, index: Optional[int], pt: Optional["fitz.Point"]) -> bool:
        """鼠标移到文字框或角上时换光标。返回 True 表示光标已经设置。"""
        cursor = None
        if index is not None:
            corner = self.handle_at(index, pt)
            if corner is not None:
                cursor = self._resize_cursor(index, corner)
            elif self.box_at(index, pt) is not None:
                cursor = Qt.SizeAllCursor
        if cursor is not None:
            self.view.viewport().setCursor(cursor)
            self._cursor_set = True
            return True
        if self._cursor_set:
            self.view.viewport().setCursor(self.tool.cursor)
            self._cursor_set = False
        return False

    def _resize_cursor(self, index: int, corner: int):
        """按角在屏幕上的方向选斜向箭头（页面可能旋转过）。"""
        box = self.selected()
        rot = self.document.page(index).rotation_matrix
        c = self._corners(box.rect)[corner] * rot
        center = fitz.Point((box.rect.x0 + box.rect.x1) / 2, (box.rect.y0 + box.rect.y1) / 2) * rot
        same_sign = (c.x - center.x) * (c.y - center.y) > 0
        return Qt.SizeFDiagCursor if same_sign else Qt.SizeBDiagCursor

    # ---------- 操作 ----------

    def _commit(self, label: str, index: int, change, uses_fonts: bool = False) -> None:
        """在一步撤销里修改文字框，改完继续选中它（修改内容后对象编号会变，change 返回新编号）。"""
        xref = self.sel[1] if self.sel else None
        result = []
        with self.document.edit(label, pages=[index], uses_fonts=uses_fonts):
            result.append(change(self.document.page(index)))
        if isinstance(result[0], int):
            xref = result[0]
        if xref is not None:
            self.select(index, xref)

    def delete(self) -> bool:
        box = self.selected()
        if box is None:
            return False
        index = self.sel[0]
        self.clear()
        with self.document.edit("删除文字", pages=[index]):
            textbox.delete_box(self.document.page(index), box)
        self.tool.status("已删除文字框。如不满意可以按 Ctrl+Z 撤销。")
        return True

    def nudge(self, dx: float, dy: float) -> bool:
        """按屏幕方向微调位置（点）。"""
        box = self.selected()
        if box is None:
            return False
        index = self.sel[0]
        derot = self.document.page(index).derotation_matrix
        d = fitz.Point(dx, dy) * derot - fitz.Point(0, 0) * derot
        self._commit("移动文字", index, lambda page: textbox.move_box(page, box, d.x, d.y))
        return True

    def edit(self, index: Optional[int] = None, box: Optional[TextBox] = None) -> None:
        """打开输入框修改文字框的内容、字体、字号、颜色。"""
        if box is None:
            box = self.selected()
            index = self.sel[0] if self.sel else None
        if box is None or index is None:
            return
        self.select(index, box.xref)
        spec = fonts.font_by_key(box.font_key)
        size = round(box.size, 1)
        dlg = TextDialog(self.view, "修改文字", text=box.text, font_key=spec.key, size=size,
                         color=box.color, bold=box.bold, italic=box.italic,
                         hint="清空内容表示删除这个文字框。Ctrl+Enter 确定。")
        if dlg.exec_() != TextDialog.Accepted:
            return
        v = dlg.values()
        unchanged = (v["text"] == box.text and v["spec"].key == spec.key and abs(v["size"] - size) < 0.05
                     and tuple(v["color"]) == tuple(box.color) and v["bold"] == box.bold
                     and v["italic"] == box.italic)
        if unchanged:
            return
        if not v["text"].strip():
            self.delete()
            return
        uses_fonts = fonts.pick_font_for_text(v["spec"], v["text"]).kind != "base14"
        self._commit("修改文字", index, lambda page: textbox.replace_box(
            page, box, v["text"], v["spec"], v["bold"], v["italic"], v["size"], v["color"]),
            uses_fonts=uses_fonts)
        self.tool.status("已修改文字。如不满意可以按 Ctrl+Z 撤销。")

    def key(self, event) -> bool:
        if self.sel is None:
            return False
        k = event.key()
        if k in (Qt.Key_Delete, Qt.Key_Backspace):
            return self.delete()
        if k == Qt.Key_Escape:
            self.clear()
            return True
        if k in (Qt.Key_Return, Qt.Key_Enter):
            self.edit()
            return True
        step = 10.0 if event.modifiers() & Qt.ShiftModifier else 1.0
        moves = {Qt.Key_Left: (-step, 0), Qt.Key_Right: (step, 0), Qt.Key_Up: (0, -step), Qt.Key_Down: (0, step)}
        if k in moves:
            return self.nudge(*moves[k])
        return False

    def add_menu_actions(self, menu, index: int, pt: "fitz.Point") -> bool:
        """右键点在文字框上时加菜单项，返回是否加了。"""
        box = self.box_at(index, pt)
        if box is None:
            return False
        self.select(index, box.xref)
        menu.addAction("修改文字…", lambda: self.edit(index, box))
        menu.addAction("删除文字框", self.delete)
        return True
