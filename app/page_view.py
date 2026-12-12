"""页面视图：连续滚动显示所有页面，负责缩放、按需渲染、坐标换算，并把鼠标事件交给当前工具。

坐标层次：
- 场景坐标：QGraphicsScene 的坐标；
- 显示坐标：PageItem 的本地坐标，单位是点，等于旋转后的页面坐标（page.rect）；
- PDF 坐标：PageItem.pdf_space 的本地坐标，等于未旋转的页面坐标，get_text、批注、insert_text 都用它。
工具在 pdf_space 里画预览，自动跟着缩放和旋转。
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import fitz
from PyQt5.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPixmap, QTransform
from PyQt5.QtWidgets import (QFrame, QGraphicsItem, QGraphicsRectItem, QGraphicsScene,
                             QGraphicsView)

GAP = 22
MAX_RENDER_PIXELS = 36_000_000


def to_qtransform(m: "fitz.Matrix") -> QTransform:
    return QTransform(m.a, m.b, m.c, m.d, m.e, m.f)


def qrect(r: "fitz.Rect") -> QRectF:
    return QRectF(r.x0, r.y0, r.width, r.height)


def frect(r: QRectF) -> "fitz.Rect":
    return fitz.Rect(r.left(), r.top(), r.right(), r.bottom())


def render_page(page: "fitz.Page", scale: float) -> QPixmap:
    """把页面渲染成 QPixmap（包含批注），scale 是像素/点。"""
    r = page.rect
    if r.width * r.height * scale * scale > MAX_RENDER_PIXELS:
        scale = (MAX_RENDER_PIXELS / max(r.width * r.height, 1)) ** 0.5
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
    img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
    return QPixmap.fromImage(img)


class _PdfSpace(QGraphicsItem):
    """不绘制任何内容的容器，变换矩阵为页面旋转矩阵，子项使用 PDF 坐标。"""

    def __init__(self, parent):
        super().__init__(parent)
        self.setFlag(QGraphicsItem.ItemHasNoContents, True)

    def boundingRect(self) -> QRectF:
        return QRectF()

    def paint(self, painter, option, widget=None):
        pass


class PageItem(QGraphicsItem):
    def __init__(self, index: int, page: "fitz.Page"):
        super().__init__()
        self.index = index
        self.size = (page.rect.width, page.rect.height)
        self.pixmap: Optional[QPixmap] = None
        self.pix_scale = 0.0
        self.dirty = True
        self.pdf_space = _PdfSpace(self)
        self.pdf_space.setTransform(to_qtransform(page.rotation_matrix))
        self.unrotated = page.rect * page.derotation_matrix

    def set_page(self, page: "fitz.Page") -> None:
        self.prepareGeometryChange()
        self.size = (page.rect.width, page.rect.height)
        self.pdf_space.setTransform(to_qtransform(page.rotation_matrix))
        self.unrotated = page.rect * page.derotation_matrix

    def boundingRect(self) -> QRectF:
        return QRectF(-8, -6, self.size[0] + 18, self.size[1] + 20)

    def page_rect(self) -> QRectF:
        return QRectF(0, 0, self.size[0], self.size[1])

    def paint(self, painter: QPainter, option, widget=None):
        w, h = self.size
        # Apple Preview 风格柔和纸张阴影
        painter.setPen(Qt.NoPen)
        for dx, dy, spread, alpha in ((0, 6, 7, 7), (0, 3, 3.5, 12), (0, 1, 1, 18)):
            painter.setBrush(QColor(0, 0, 0, alpha))
            painter.drawRoundedRect(QRectF(-spread + dx, -spread * 0.4 + dy, w + 2 * spread, h + 1.4 * spread), 3, 3)
        painter.setBrush(Qt.white)
        painter.drawRect(QRectF(0, 0, w, h))
        if self.pixmap is not None:
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
            painter.drawPixmap(QRectF(0, 0, w, h), self.pixmap, QRectF(self.pixmap.rect()))
        pen = QPen(QColor(220, 220, 226))
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(QRectF(0, 0, w, h))


class PageView(QGraphicsView):
    currentPageChanged = pyqtSignal(int)
    zoomChanged = pyqtSignal(float)
    statusMessage = pyqtSignal(str)

    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.document = document
        self.scene_ = QGraphicsScene(self)
        self.setScene(self.scene_)
        self.setBackgroundBrush(QColor("#EFEFF4"))
        self.setFrameShape(QFrame.NoFrame)
        self.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.setRenderHint(QPainter.Antialiasing, True)
        self.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.NoAnchor)
        self.setMouseTracking(True)
        self.items_: List[PageItem] = []
        self.zoom = 1.0
        self.fit_mode: Optional[str] = "width"
        self.current_page = 0
        self.tool = None
        self._press_page: Optional[int] = None
        self._pan = None
        self._search_items: List[QGraphicsRectItem] = []

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(15)
        self._render_timer.timeout.connect(self._render_visible)

        self.verticalScrollBar().valueChanged.connect(self._on_scroll)
        self.horizontalScrollBar().valueChanged.connect(lambda _v: self._render_timer.start())
        document.changed.connect(self._on_doc_changed)

    # ---------- 布局 ----------

    def _rebuild(self) -> None:
        keep_page = self.current_page
        if self.tool is not None:
            self.tool.on_rebuild()
        self._search_items = []
        self.scene_.clear()
        self.items_ = []
        doc = self.document.doc
        if doc is None:
            self.scene_.setSceneRect(QRectF(0, 0, 1, 1))
            return
        for i in range(doc.page_count):
            item = PageItem(i, doc[i])
            self.scene_.addItem(item)
            self.items_.append(item)
        if self.fit_mode:
            self.zoom = self._fit_zoom(self.fit_mode)
        self._layout()
        self.go_to_page(min(keep_page, len(self.items_) - 1))
        self.zoomChanged.emit(self.zoom)

    def _layout(self) -> None:
        if not self.items_:
            return
        maxw = max(it.size[0] for it in self.items_) * self.zoom
        y = GAP
        for it in self.items_:
            it.setScale(self.zoom)
            it.setPos(GAP + (maxw - it.size[0] * self.zoom) / 2, y)
            y += it.size[1] * self.zoom + GAP
        self.scene_.setSceneRect(QRectF(0, 0, maxw + 2 * GAP, y))
        self._render_timer.start()

    def _fit_zoom(self, mode: str) -> float:
        if not self.items_:
            return 1.0
        vw = self.viewport().width() - 2 * GAP
        vh = self.viewport().height() - 2 * GAP
        idx = min(self.current_page, len(self.items_) - 1)
        if mode == "width":
            w = max(it.size[0] for it in self.items_)
            return max(0.1, vw / w)
        w, h = self.items_[idx].size
        return max(0.1, min(vw / w, vh / h))

    def _on_doc_changed(self, pages) -> None:
        doc = self.document.doc
        if pages is None or doc is None or len(self.items_) != doc.page_count:
            self._rebuild()
        else:
            for i in pages:
                if 0 <= i < len(self.items_):
                    it = self.items_[i]
                    page = doc[i]
                    if (page.rect.width, page.rect.height) != it.size:
                        it.set_page(page)
                        self._layout()
                    it.dirty = True
            self._render_timer.start()
        if self.tool is not None:
            self.tool.on_doc_changed(pages)

    # ---------- 渲染 ----------

    def _visible_scene_rect(self) -> QRectF:
        return self.mapToScene(self.viewport().rect()).boundingRect()

    def _render_visible(self) -> None:
        doc = self.document.doc
        if doc is None:
            return
        vis = self._visible_scene_rect()
        margin = vis.height() * 0.5
        near = vis.adjusted(0, -margin, 0, margin)
        far = vis.adjusted(0, -vis.height() * 3, 0, vis.height() * 3)
        dpr = self.devicePixelRatioF() if hasattr(self, "devicePixelRatioF") else 1.0
        target = self.zoom * dpr
        rendered = 0
        for it in self.items_:
            r = it.sceneBoundingRect()
            if r.intersects(near):
                if it.dirty or it.pixmap is None or abs(it.pix_scale - target) > 1e-3:
                    it.pixmap = render_page(doc[it.index], target)
                    it.pix_scale = target
                    it.dirty = False
                    it.update()
                    rendered += 1
                    if rendered >= 3:  # 一次最多渲染几页，保持界面流畅
                        self._render_timer.start(0)
                        return
            elif not r.intersects(far) and it.pixmap is not None:
                it.pixmap = None  # 释放离得远的页面
                it.pix_scale = 0

    def refresh_all(self) -> None:
        for it in self.items_:
            it.dirty = True
        self._render_timer.start()

    # ---------- 缩放、跳转 ----------

    def set_zoom(self, zoom: float, anchor: Optional[QPointF] = None, fit_mode: Optional[str] = None) -> None:
        zoom = max(0.1, min(zoom, 8.0))
        self.fit_mode = fit_mode
        if not self.items_:
            self.zoom = zoom
            self.zoomChanged.emit(zoom)
            return
        vp = anchor if anchor is not None else QPointF(self.viewport().width() / 2, self.viewport().height() / 2)
        scene_pt = self.mapToScene(vp.toPoint())
        hit = self.hit_test(scene_pt, clamp=True)
        self.zoom = zoom
        self._layout()
        if hit is not None:
            idx, local = hit
            it = self.items_[idx]
            new_scene = it.mapToScene(local)
            self.horizontalScrollBar().setValue(int(new_scene.x() - vp.x()))
            self.verticalScrollBar().setValue(int(new_scene.y() - vp.y()))
        self.zoomChanged.emit(self.zoom)

    def zoom_in(self) -> None:
        self.set_zoom(self.zoom * 1.2)

    def zoom_out(self) -> None:
        self.set_zoom(self.zoom / 1.2)

    def fit(self, mode: str) -> None:
        self.set_zoom(self._fit_zoom(mode), fit_mode=mode)
        self.go_to_page(self.current_page)

    def go_to_page(self, index: int) -> None:
        if not self.items_:
            return
        index = max(0, min(index, len(self.items_) - 1))
        it = self.items_[index]
        self.verticalScrollBar().setValue(int(it.y() - GAP / 2))
        self._set_current(index)
        self._render_timer.start()

    def show_pdf_rect(self, index: int, rect: "fitz.Rect") -> None:
        """滚动到能看见这个区域（PDF 坐标）的位置。"""
        if not (0 <= index < len(self.items_)):
            return
        it = self.items_[index]
        scene_rect = it.pdf_space.mapRectToScene(qrect(rect))
        self.ensureVisible(scene_rect, 80, 120)
        self._render_timer.start()

    def _on_scroll(self, _value) -> None:
        self._render_timer.start()
        if not self.items_:
            return
        vis = self._visible_scene_rect()
        probe = vis.top() + vis.height() * 0.35
        best = self.current_page
        for it in self.items_:
            r = it.sceneBoundingRect()
            if r.top() - GAP <= probe <= r.bottom():
                best = it.index
                break
        self._set_current(best)

    def _set_current(self, index: int) -> None:
        if index != self.current_page:
            self.current_page = index
            self.currentPageChanged.emit(index)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.fit_mode and self.items_:
            z = self._fit_zoom(self.fit_mode)
            if abs(z - self.zoom) > 1e-3:
                self.zoom = z
                self._layout()
                self.zoomChanged.emit(z)
        self._render_timer.start()

    # ---------- 坐标 ----------

    def hit_test(self, scene_pt: QPointF, clamp: bool = False) -> Optional[Tuple[int, QPointF]]:
        """场景坐标下的点落在哪一页，返回 (页码, 显示坐标)。clamp 时取垂直方向最近的页面。"""
        best = None
        best_d = None
        for it in self.items_:
            r = it.sceneBoundingRect()
            if r.contains(scene_pt):
                return it.index, it.mapFromScene(scene_pt)
            if clamp:
                d = 0 if r.top() <= scene_pt.y() <= r.bottom() else min(abs(r.top() - scene_pt.y()),
                                                                          abs(r.bottom() - scene_pt.y()))
                if best_d is None or d < best_d:
                    best, best_d = it, d
        if best is not None:
            return best.index, best.mapFromScene(scene_pt)
        return None

    def pdf_point(self, index: int, scene_pt: QPointF, clamp: bool = True) -> "fitz.Point":
        """场景坐标转成第 index 页的 PDF 坐标（未旋转），可限制在页面范围内。"""
        it = self.items_[index]
        p = it.pdf_space.mapFromScene(scene_pt)
        pt = fitz.Point(p.x(), p.y())
        if clamp:
            r = it.unrotated
            pt = fitz.Point(min(max(pt.x, r.x0), r.x1), min(max(pt.y, r.y0), r.y1))
        return pt

    def page_item(self, index: int) -> PageItem:
        return self.items_[index]

    def add_overlay(self, index: int, item: QGraphicsItem) -> QGraphicsItem:
        """在第 index 页的 PDF 坐标系里加一个覆盖层图形。"""
        item.setParentItem(self.items_[index].pdf_space)
        return item

    def add_display_overlay(self, index: int, item: QGraphicsItem) -> QGraphicsItem:
        """在第 index 页的显示坐标系（旋转后、单位为点）里加一个覆盖层图形。"""
        item.setParentItem(self.items_[index])
        return item

    def remove_overlay(self, item: Optional[QGraphicsItem]) -> None:
        if item is None:
            return
        try:
            if item.scene() is not None:
                self.scene_.removeItem(item)
        except RuntimeError:
            pass

    # ---------- 搜索高亮 ----------

    def set_search_hits(self, hits: List[Tuple[int, "fitz.Rect"]], current: int) -> None:
        for item in self._search_items:
            self.remove_overlay(item)
        self._search_items = []
        for k, (pno, rect) in enumerate(hits):
            if pno >= len(self.items_):
                continue
            item = QGraphicsRectItem(qrect(rect))
            color = QColor(255, 120, 0, 110) if k == current else QColor(255, 220, 0, 90)
            item.setBrush(QBrush(color))
            item.setPen(QPen(Qt.NoPen))
            self.add_overlay(pno, item)
            self._search_items.append(item)
        if 0 <= current < len(hits):
            self.show_pdf_rect(hits[current][0], hits[current][1])

    # ---------- 工具与鼠标 ----------

    def set_tool(self, tool) -> None:
        if self.tool is not None:
            self.tool.deactivate()
        self.tool = tool
        self.setDragMode(QGraphicsView.ScrollHandDrag if getattr(tool, "hand", False)
                         else QGraphicsView.NoDrag)
        self.viewport().setCursor(tool.cursor if tool is not None else Qt.ArrowCursor)
        if tool is not None:
            tool.activate()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MiddleButton:
            # 按住中键拖动页面（任何工具下都可以）
            self._pan = (event.pos(), self.horizontalScrollBar().value(), self.verticalScrollBar().value())
            self.viewport().setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        if self.tool is None or getattr(self.tool, "hand", False):
            super().mousePressEvent(event)
            return
        scene_pt = self.mapToScene(event.pos())
        hit = self.hit_test(scene_pt)
        if hit is None:
            self._press_page = None
            if event.button() == Qt.LeftButton:
                self.tool.press_outside()
            return
        self._press_page = hit[0]
        pt = self.pdf_point(hit[0], scene_pt, clamp=False)
        if event.button() == Qt.LeftButton:
            if event.type() == QEvent.MouseButtonDblClick:
                self.tool.double_click(hit[0], pt, event)
            else:
                self.tool.press(hit[0], pt, event)
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        self.mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._pan is not None:
            start, h, v = self._pan
            d = event.pos() - start
            self.horizontalScrollBar().setValue(h - d.x())
            self.verticalScrollBar().setValue(v - d.y())
            return
        if self.tool is None or getattr(self.tool, "hand", False):
            super().mouseMoveEvent(event)
            return
        scene_pt = self.mapToScene(event.pos())
        if event.buttons() & Qt.LeftButton and self._press_page is not None:
            self.tool.drag(self._press_page, self.pdf_point(self._press_page, scene_pt), event)
        else:
            hit = self.hit_test(scene_pt)
            if hit is not None:
                self.tool.hover(hit[0], self.pdf_point(hit[0], scene_pt, clamp=False), event)
            else:
                self.tool.hover(None, None, event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MiddleButton:
            self._pan = None
            self.viewport().setCursor(self.tool.cursor if self.tool is not None else Qt.ArrowCursor)
            return
        if self.tool is None or getattr(self.tool, "hand", False):
            super().mouseReleaseEvent(event)
            return
        if event.button() == Qt.LeftButton and self._press_page is not None:
            scene_pt = self.mapToScene(event.pos())
            self.tool.release(self._press_page, self.pdf_point(self._press_page, scene_pt), event)
        self._press_page = None

    def contextMenuEvent(self, event) -> None:
        if self.tool is None:
            return
        scene_pt = self.mapToScene(event.pos())
        hit = self.hit_test(scene_pt)
        if hit is not None:
            self.tool.context_menu(hit[0], self.pdf_point(hit[0], scene_pt, clamp=False), event.globalPos())

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.ControlModifier:
            factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
            self.set_zoom(self.zoom * factor, anchor=QPointF(event.pos()))
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event) -> None:
        if self.tool is not None and self.tool.key(event):
            event.accept()
            return
        if event.key() in (Qt.Key_PageDown, Qt.Key_PageUp) and not self.verticalScrollBar().isVisible():
            self.go_to_page(self.current_page + (1 if event.key() == Qt.Key_PageDown else -1))
            return
        super().keyPressEvent(event)
