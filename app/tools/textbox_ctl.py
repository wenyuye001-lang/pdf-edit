"""文字框的选中、移动、调整宽度自动换行、缩放、修改、删除。“选择”“添加文字”“修改文字”三个工具共用。

选中后显示虚线框和 6 个控制点（四个角 + 左右中点）：
- 拖动框内移动；
- 拖动左右中点或四个角调整框宽，内容自动换行并实时预览；
- 按住 Shift 拖动四个角按比例放大缩小字号；
- 双击或右键“修改文字与格式…”改内容和样式，Delete 删除，方向键微调位置（Shift 加大步长）。
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

import fitz
from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PyQt5.QtWidgets import QApplication, QGraphicsItem, QGraphicsRectItem

from app import fonts
from app.dialogs.text_dialog import TextDialog
from app.dialogs.widgets import qt_font_for
from app.ops import textbox
from app.ops.textbox import TextBox
from app.page_view import qrect
from app.tools.base import cosmetic_pen, qcolor

HANDLE_PX = 8  # 控制点小方块的大小（屏幕像素）
SELECTED_TIP = (
    "已选中文字框：拖动移动，拖左右边或四角调整宽度并自动换行（按住 Shift 拖四角缩放字号），"
    "双击修改文字与格式，按 Delete 删除。"
)

# 控制点编号：0=左上 1=右上 2=右下 3=左下 4=左中 5=右中
_LEFT_HANDLES = (0, 3, 4)
_TOP_HANDLES = (0, 1)
_CORNER_HANDLES = (0, 1, 2, 3)


class _WrapPreviewItem(QGraphicsItem):
    """拖动文字框边角调整宽度时，在页面上实时预览自动换行后的文字排布（显示坐标系）。"""

    def __init__(self, orig_rect: "fitz.Rect", new_rect: "fitz.Rect", lines: Sequence[str],
                 spec: "fonts.FontSpec", box: TextBox, pad: float):
        super().__init__()
        self._orig = qrect(orig_rect)
        self._new = qrect(new_rect)
        self._bounds = self._orig.united(self._new).adjusted(-4, -4, 4, 4)
        self._lines = list(lines)
        self._spec = spec
        self._box = box
        self._pad = pad

    def boundingRect(self) -> QRectF:
        return self._bounds

    def paint(self, painter: QPainter, option, widget=None) -> None:
        # 遮盖原位置，避免旧文字和实时换行预览重影
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255, 225))
        painter.drawRect(self._orig)

        # 绘制新框背景
        painter.setBrush(QColor(255, 255, 255, 235))
        painter.drawRect(self._new)

        # 绘制实时换行后的文字预览（按精确点大小缩放，不受屏幕 DPI 偏移影响）
        box = self._box
        size = box.size
        if size <= 0 or not self._lines:
            return
        fitz_font = fonts.measure_font(self._spec, box.bold, box.italic)
        asc = fitz_font.ascender if fitz_font.ascender > 0 else 0.9
        base_f = qt_font_for(self._spec, 100.0, bold=box.bold, italic=box.italic,
                             underline=box.underline, strikeout=box.strikeout, clamp_size=False)
        base_f.setPixelSize(100)
        painter.save()
        painter.setClipRect(self._new)
        painter.setPen(QPen(qcolor(box.color)))
        painter.setFont(base_f)
        scale = size / 100.0
        extra_r = size * 0.22 if box.italic else 0.0
        content_w = max(1.0, self._new.width() - 2 * self._pad - extra_r)
        top_x = self._new.left() + self._pad
        top_y = self._new.top() + self._pad
        for i, line in enumerate(self._lines):
            if not line:
                continue
            lw = fonts.measure_text_width(line, self._spec, box.bold, box.italic, size)
            if box.align == "center":
                x = top_x + max(0.0, (content_w - lw) / 2.0)
            elif box.align == "right":
                x = top_x + max(0.0, content_w - lw)
            else:
                x = top_x
            y = top_y + size * asc + i * size * box.line_height
            painter.save()
            painter.translate(x, y)
            painter.scale(scale, scale)
            painter.drawText(0, 0, line)
            painter.restore()
        painter.restore()


class TextBoxController:
    def __init__(self, tool):
        self.tool = tool
        self.sel: Optional[Tuple[int, int]] = None  # (页码, 对象编号)
        self._cache: Dict[int, List[TextBox]] = {}
        self._items: List[QGraphicsItem] = []
        self._mode: Optional[str] = None  # move / reflow / scale
        self._handle: Optional[int] = None
        self._start: Optional[fitz.Point] = None
        self._anchor: Optional[fitz.Point] = None
        self._corner: Optional[fitz.Point] = None
        self._orig_disp: Optional[fitz.Rect] = None
        self._new_rect: Optional[fitz.Rect] = None
        self._reflow_target: Optional[Tuple[fitz.Point, float]] = None  # (display_top_left, wrap_width)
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
        """正在拖动（移动、调整换行宽度或缩放）选中的文字框。"""
        return self._mode is not None

    def _tolerance(self) -> float:
        return (HANDLE_PX / 2 + 4) / max(self.view.zoom, 0.01)

    def _display_handles(self, disp: "fitz.Rect") -> List[fitz.Point]:
        """显示坐标系下 6 个控制点：左上、右上、右下、左下、左中、右中。"""
        ym = (disp.y0 + disp.y1) / 2.0
        return [
            fitz.Point(disp.x0, disp.y0),
            fitz.Point(disp.x1, disp.y0),
            fitz.Point(disp.x1, disp.y1),
            fitz.Point(disp.x0, disp.y1),
            fitz.Point(disp.x0, ym),
            fitz.Point(disp.x1, ym),
        ]

    def _pdf_handles(self, page: "fitz.Page", pdf_rect: "fitz.Rect") -> List[fitz.Point]:
        disp = pdf_rect * page.rotation_matrix
        disp.normalize()
        derot = page.derotation_matrix
        return [p * derot for p in self._display_handles(disp)]

    def handle_at(self, index: int, pt: "fitz.Point") -> Optional[int]:
        box = self.selected()
        if box is None or self.sel[0] != index:
            return None
        page = self.document.page(index)
        disp = textbox.box_display_rect(page, box)
        dpt = pt * page.rotation_matrix
        tol = self._tolerance()
        for i, c in enumerate(self._display_handles(disp)):
            if abs(dpt.x - c.x) <= tol and abs(dpt.y - c.y) <= tol:
                return i
        return None

    # ---------- 覆盖层 ----------

    def _draw(self, index: int, pdf_rect: "fitz.Rect", preview_item: Optional[QGraphicsItem] = None) -> None:
        self._remove_items()
        if preview_item is not None:
            self._items.append(self.view.add_display_overlay(index, preview_item))
        frame = QGraphicsRectItem(qrect(pdf_rect))
        frame.setPen(cosmetic_pen(QColor(37, 99, 235), 1.5, Qt.DashLine))
        frame.setBrush(QBrush(QColor(37, 99, 235, 16 if preview_item is None else 8)))
        self._items.append(self.view.add_overlay(index, frame))
        half = HANDLE_PX / 2
        page = self.document.page(index)
        for i, c in enumerate(self._pdf_handles(page, pdf_rect)):
            h = QGraphicsRectItem(QRectF(-half, -half, HANDLE_PX, HANDLE_PX))
            h.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
            h.setPen(cosmetic_pen(QColor(37, 99, 235), 1.2))
            # 左右中点用淡蓝填充提示“拖宽度自动换行”，四角白底
            h.setBrush(QBrush(QColor(219, 234, 254) if i in (4, 5) else Qt.white))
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
        self._handle = None
        self._reflow_target = None

    def forget(self) -> None:
        self._items = []
        self.sel = None
        self._mode = None
        self._handle = None
        self._reflow_target = None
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
        handle = self.handle_at(index, pt)
        box = self.selected() if handle is not None else self.box_at(index, pt)
        if box is None:
            return False
        if self.sel != (index, box.xref):
            self.select(index, box.xref)
            self.tool.status(SELECTED_TIP)
        self._start = pt
        self._new_rect = None
        self._reflow_target = None
        self._handle = handle
        if handle is not None:
            page = self.document.page(index)
            self._orig_disp = textbox.box_display_rect(page, box)
            shift = bool(QApplication.keyboardModifiers() & Qt.ShiftModifier)
            if handle in _CORNER_HANDLES and shift:
                handles = self._pdf_handles(page, box.rect)
                self._mode = "scale"
                self._corner = handles[handle]
                self._anchor = handles[(handle + 2) % 4]
            else:
                self._mode = "reflow"
        else:
            self._mode = "move"
        return True

    def drag(self, index: int, pt: "fitz.Point", event=None) -> bool:
        if self._mode is None:
            return False
        box = self.selected()
        if box is None or self.sel[0] != index:
            return True
        page = self.document.page(index)
        r = box.rect
        if self._mode == "move":
            dx, dy = pt.x - self._start.x, pt.y - self._start.y
            if self._new_rect is None and abs(dx) + abs(dy) < 2:
                return True
            self._new_rect = r + (dx, dy, dx, dy)
            self._draw(index, self._new_rect)
            return True

        # 拖动四个角期间按下或松开 Shift 可随时切换“自动换行”与“等比缩放字号”
        shift = (bool(event.modifiers() & Qt.ShiftModifier) if event is not None
                 else bool(QApplication.keyboardModifiers() & Qt.ShiftModifier))
        if self._handle in _CORNER_HANDLES:
            if shift and self._mode != "scale":
                handles = self._pdf_handles(page, box.rect)
                self._mode = "scale"
                self._corner = handles[self._handle]
                self._anchor = handles[(self._handle + 2) % 4]
                self._reflow_target = None
            elif not shift and self._mode == "scale":
                self._mode = "reflow"
                self._new_rect = None

        if self._mode == "scale":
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
            self.tool.status("等比缩放字号：%.1f pt（松开 Shift 改为自动换行）" % (box.size * s))
            self._draw(index, self._new_rect)
            return True

        # reflow 模式：按新宽度重新自动换行，实时更新外框高度和文字预览
        orig = self._orig_disp
        if orig is None:
            return True
        if self._reflow_target is None and abs(pt.x - self._start.x) + abs(pt.y - self._start.y) < 2:
            return True
        dpt = pt * page.rotation_matrix
        pad = box.size * 0.25
        extra_r = box.size * 0.22 if box.italic else 0.0
        min_outer_w = textbox.MIN_WRAP_WIDTH + 2 * pad + extra_r
        if self._handle in _LEFT_HANDLES:
            desired_outer_w = max(min_outer_w, orig.x1 - dpt.x)
        else:
            desired_outer_w = max(min_outer_w, dpt.x - orig.x0)
        new_wrap_w = max(textbox.MIN_WRAP_WIDTH, desired_outer_w - 2 * pad - extra_r)
        spec = fonts.pick_font_for_text(fonts.font_by_key(box.font_key), box.text)
        lines, calc_w, calc_h, pad = textbox.box_outer_metrics(
            box.text, spec, box.bold, box.italic, box.size,
            line_height=box.line_height, wrap_width=new_wrap_w, underline=box.underline,
        )
        new_x0 = orig.x1 - calc_w if self._handle in _LEFT_HANDLES else orig.x0
        new_y0 = orig.y1 - calc_h if self._handle in _TOP_HANDLES else orig.y0
        new_disp = fitz.Rect(new_x0, new_y0, new_x0 + calc_w, new_y0 + calc_h)
        new_pdf = new_disp * page.derotation_matrix
        new_pdf.normalize()
        self._new_rect = new_pdf
        self._reflow_target = (fitz.Point(new_x0 + pad, new_y0 + pad), new_wrap_w)
        preview = _WrapPreviewItem(orig, new_disp, lines, spec, box, pad)
        self._draw(index, new_pdf, preview_item=preview)
        self.tool.status("宽度：%.0f pt，自动换行 %d 行（按住 Shift 拖四角可缩放字号）" % (new_wrap_w, len(lines)))
        return True

    def release(self, index: int, pt: "fitz.Point") -> bool:
        if self._mode is None:
            return False
        mode = self._mode
        new_rect = self._new_rect
        reflow = self._reflow_target
        self._mode = None
        self._handle = None
        self._new_rect = None
        self._reflow_target = None
        self._orig_disp = None
        box = self.selected()
        if box is None:
            return True
        if mode == "reflow":
            if reflow is None:
                self._draw(index, box.rect)
                return True
            top_left, wrap_w = reflow
            spec = fonts.font_by_key(box.font_key)
            uses_fonts = textbox.uses_embedded_fonts(spec, box.text, box.bold, box.italic)
            self._commit("调整文字框宽度", index,
                         lambda page: textbox.reflow_box(page, box, top_left, wrap_w),
                         uses_fonts=uses_fonts)
            return True
        if new_rect is None:
            return True
        label = "移动文字" if mode == "move" else "缩放文字"
        self._commit(label, index, lambda page: textbox.set_box_rect(page, box, new_rect))
        return True

    def hover(self, index: Optional[int], pt: Optional["fitz.Point"]) -> bool:
        """鼠标移到文字框或控制点上时换光标。返回 True 表示光标已经设置。"""
        cursor = None
        if index is not None:
            handle = self.handle_at(index, pt)
            if handle is not None:
                cursor = self._resize_cursor(handle)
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

    def _resize_cursor(self, handle: int):
        if handle in (0, 2):
            return Qt.SizeFDiagCursor
        if handle in (1, 3):
            return Qt.SizeBDiagCursor
        return Qt.SizeHorCursor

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

    def _default_wrap_width(self, index: int, box: TextBox) -> float:
        page = self.document.page(index)
        tl = textbox.box_display_top_left(page, box)
        return max(120.0, page.rect.width - tl.x - 24.0)

    def _reflow_to_width(self, index: int, box: TextBox, wrap_width: Optional[float], label: str) -> None:
        self.select(index, box.xref)
        page = self.document.page(index)
        top_left = textbox.box_display_top_left(page, box)
        spec = fonts.font_by_key(box.font_key)
        uses_fonts = textbox.uses_embedded_fonts(spec, box.text, box.bold, box.italic)
        self._commit(label, index,
                     lambda p: textbox.reflow_box(p, box, top_left, wrap_width),
                     uses_fonts=uses_fonts)

    def edit(self, index: Optional[int] = None, box: Optional[TextBox] = None) -> None:
        """打开输入框修改文字框的内容、字体、字号、颜色及排版格式。"""
        if box is None:
            box = self.selected()
            index = self.sel[0] if self.sel else None
        if box is None or index is None:
            return
        self.select(index, box.xref)
        spec = fonts.font_by_key(box.font_key)
        size = round(box.size, 1)
        cur_wrap = round(box.wrap_width, 1) if box.wrap_width is not None else None
        dlg = TextDialog(
            self.view, "修改文字与格式", text=box.text, font_key=spec.key, size=size,
            color=box.color, bold=box.bold, italic=box.italic,
            underline=box.underline, strikeout=box.strikeout,
            align=box.align, line_height=box.line_height,
            wrap_width=cur_wrap, default_wrap_width=self._default_wrap_width(index, box),
            hint="清空内容表示删除这个文字框。确定后拖动左右边或四角可随时调整自动换行。Ctrl+Enter 确定。",
        )
        if dlg.exec_() != TextDialog.Accepted:
            return
        v = dlg.values()
        wrap_same = (v["wrap_width"] is None and cur_wrap is None) or (
            v["wrap_width"] is not None and cur_wrap is not None and abs(v["wrap_width"] - cur_wrap) < 0.5
        )
        unchanged = (
            v["text"] == box.text and v["spec"].key == spec.key and abs(v["size"] - size) < 0.05
            and tuple(v["color"]) == tuple(box.color) and v["bold"] == box.bold
            and v["italic"] == box.italic and v["underline"] == box.underline
            and v["strikeout"] == box.strikeout and v["align"] == box.align
            and abs(v["line_height"] - box.line_height) < 0.01 and wrap_same
        )
        if unchanged:
            return
        if not v["text"].strip():
            self.delete()
            return
        uses_fonts = textbox.uses_embedded_fonts(v["spec"], v["text"], v["bold"], v["italic"])
        self._commit(
            "修改文字", index,
            lambda page: textbox.replace_box(
                page, box, v["text"], v["spec"], v["bold"], v["italic"], v["size"], v["color"],
                line_height=v["line_height"], align=v["align"],
                underline=v["underline"], strikeout=v["strikeout"], wrap_width=v["wrap_width"],
            ),
            uses_fonts=uses_fonts,
        )
        self.tool.status("已修改文字。拖动左右边或四角可调整自动换行，Ctrl+Z 可撤销。")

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
        menu.addAction("修改文字与格式…", lambda: self.edit(index, box))
        menu.addAction("按页面宽度自动换行",
                       lambda: self._reflow_to_width(index, box, self._default_wrap_width(index, box), "按页宽自动换行"))
        if box.wrap_width is not None:
            menu.addAction("取消固定宽度（按回车换行）",
                           lambda: self._reflow_to_width(index, box, None, "取消固定宽度"))
        menu.addSeparator()
        menu.addAction("删除文字框", self.delete)
        return True
