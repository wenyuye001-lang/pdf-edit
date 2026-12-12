"""工具基类和公共部件。

每个工具接收的坐标都是“未旋转的 PDF 坐标”（fitz.Point），预览图形放在对应页面的 pdf_space 里。
"""
from __future__ import annotations

from typing import Dict, List, Optional

import fitz
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QBrush, QColor, QPen
from PyQt5.QtWidgets import QApplication, QGraphicsRectItem

from app.ops import annots
from app.page_view import qrect


class ToolSettings:
    """工具共用的设置：颜色、线宽、文字样式、签名图片。"""

    def __init__(self):
        self.color = (1.0, 0.0, 0.0)
        self.highlight_color = (1.0, 0.9, 0.0)
        self.line_width = 1.5
        self.text_font_key: Optional[str] = None
        self.text_size = 14.0
        self.text_color = (0.0, 0.0, 0.0)
        self.text_bold = False
        self.text_italic = False
        self.text_underline = False
        self.text_strikeout = False
        self.text_align = "left"
        self.text_line_height = 1.3
        self.stamp_image: Optional[bytes] = None


def qcolor(rgb, alpha: int = 255) -> QColor:
    return QColor(int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255), alpha)


def cosmetic_pen(color: QColor, width: float = 1.0, style=Qt.SolidLine) -> QPen:
    pen = QPen(color, width, style)
    pen.setCosmetic(True)
    return pen


class Tool:
    """工具基类。ctx 是主窗口，提供 view、document、settings、status() 等。"""

    name = ""
    cursor = Qt.ArrowCursor
    hand = False

    def __init__(self, ctx):
        self.ctx = ctx

    @property
    def view(self):
        return self.ctx.view

    @property
    def document(self):
        return self.ctx.document

    @property
    def settings(self) -> ToolSettings:
        return self.ctx.settings

    def status(self, text: str) -> None:
        self.ctx.status(text)

    # 生命周期
    def activate(self) -> None:
        pass

    def deactivate(self) -> None:
        self.clear_overlays()

    def clear_overlays(self) -> None:
        pass

    def on_rebuild(self) -> None:
        """页面视图要重建了：覆盖层图形马上会被删除，丢掉对它们的引用。"""
        self.forget_overlays()

    def forget_overlays(self) -> None:
        pass

    def on_doc_changed(self, pages) -> None:
        pass

    # 鼠标和键盘
    def press(self, index: int, pt: "fitz.Point", event) -> None:
        pass

    def drag(self, index: int, pt: "fitz.Point", event) -> None:
        pass

    def release(self, index: int, pt: "fitz.Point", event) -> None:
        pass

    def hover(self, index: Optional[int], pt: Optional["fitz.Point"], event) -> None:
        pass

    def double_click(self, index: int, pt: "fitz.Point", event) -> None:
        self.press(index, pt, event)

    def press_outside(self) -> None:
        pass

    def key(self, event) -> bool:
        return False

    def context_menu(self, index: int, pt: "fitz.Point", global_pos) -> None:
        pass


class TextSelector:
    """按住鼠标拖动选择文字，供“选择”和“高亮/下划线/删除线”工具共用。"""

    def __init__(self, tool: Tool, color: QColor):
        self.tool = tool
        self.color = color
        self.page: Optional[int] = None
        self.start: Optional[fitz.Point] = None
        self.words: List[tuple] = []
        self.selected: List[tuple] = []
        self._items: List[QGraphicsRectItem] = []
        self._cache: Dict[int, List[tuple]] = {}

    def page_words(self, index: int) -> List[tuple]:
        if index not in self._cache:
            self._cache[index] = annots.page_chars(self.tool.document.page(index))
        return self._cache[index]

    def invalidate(self) -> None:
        self._cache.clear()

    def has_text_at(self, index: int, pt: "fitz.Point") -> bool:
        for w in self.page_words(index):
            r = fitz.Rect(w[:4])
            r.x0 -= 2
            r.x1 += 2
            if r.contains(pt):
                return True
        return False

    def begin(self, index: int, pt: "fitz.Point") -> None:
        self.clear()
        self.page = index
        self.start = pt
        self.words = self.page_words(index)

    def update(self, pt: "fitz.Point") -> None:
        if self.page is None or self.start is None:
            return
        if abs(pt.x - self.start.x) < 2 and abs(pt.y - self.start.y) < 2:
            self.selected = []
        else:
            self.selected = annots.chars_between(self.words, self.start, pt) if self.words else []
        self._draw()

    def _draw(self) -> None:
        for it in self._items:
            self.tool.view.remove_overlay(it)
        self._items = []
        if self.page is None:
            return
        for r in annots.line_rects(self.selected):
            item = QGraphicsRectItem(qrect(r))
            item.setBrush(QBrush(self.color))
            item.setPen(QPen(Qt.NoPen))
            self.tool.view.add_overlay(self.page, item)
            self._items.append(item)

    def rects(self) -> List["fitz.Rect"]:
        return annots.line_rects(self.selected)

    def text(self) -> str:
        return annots.chars_text(self.selected)

    def copy(self) -> bool:
        if not self.selected:
            return False
        QApplication.clipboard().setText(self.text())
        return True

    def clear(self) -> None:
        for it in self._items:
            self.tool.view.remove_overlay(it)
        self._items = []
        self.selected = []
        self.page = None
        self.start = None

    def forget(self) -> None:
        self._items = []
        self.selected = []
        self.page = None
        self.start = None
        self._cache.clear()
