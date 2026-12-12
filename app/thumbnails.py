"""左侧缩略图：点击跳转，多选，拖动调整页面顺序，右键菜单。"""
from __future__ import annotations

from typing import List

from PyQt5.QtCore import QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import QAbstractItemView, QFrame, QListView, QListWidget, QListWidgetItem, QMenu

from app.page_view import render_page

THUMB_W = 124


def _framed_pixmap(pm: QPixmap) -> QPixmap:
    """给缩略图加精致细边框和轻微底影，在浅色侧边栏里清晰立体。"""
    dpr = pm.devicePixelRatioF() if hasattr(pm, "devicePixelRatioF") else 1.0
    lw = int(round(pm.width() / dpr))
    lh = int(round(pm.height() / dpr))
    pad = 4
    out = QPixmap(int((lw + pad * 2) * dpr), int((lh + pad * 2) * dpr))
    out.fill(Qt.transparent)
    out.setDevicePixelRatio(dpr)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 16))
    p.drawRoundedRect(QRectF(pad + 0.5, pad + 1.5, lw, lh), 2.5, 2.5)
    p.drawPixmap(QRectF(pad, pad, lw, lh), pm, QRectF(pm.rect()))
    p.setPen(QPen(QColor("#D8D8DF"), 1.0))
    p.setBrush(Qt.NoBrush)
    p.drawRect(QRectF(pad + 0.5, pad + 0.5, lw - 1, lh - 1))
    p.end()
    return out


def _icon(pm: QPixmap) -> QIcon:
    """选中时也显示原图，不要整页染成蓝色。"""
    framed = _framed_pixmap(pm)
    icon = QIcon(framed)
    icon.addPixmap(framed, QIcon.Selected)
    return icon


class ThumbnailList(QListWidget):
    pageClicked = pyqtSignal(int)
    movePagesRequested = pyqtSignal(list, int)  # (要移动的页码, 移到原第几页之前)

    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.document = document
        self.context_actions = lambda: []
        self.setViewMode(QListView.IconMode)
        self.setFlow(QListView.TopToBottom)
        self.setWrapping(False)
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Snap)
        self.setIconSize(QSize(THUMB_W + 8, int(THUMB_W * 1.42) + 8))
        self.setSpacing(8)
        self.setUniformItemSizes(False)
        self.setFrameShape(QFrame.NoFrame)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setMinimumWidth(THUMB_W + 52)
        self.setStyleSheet(
            "QListWidget { background: #FAFAFC; border-right: 1px solid #EBEBF0; color: #6E6E73; padding: 10px 8px; outline: 0; }"
            "QListWidget::item { padding: 6px; border-radius: 10px; border: 1.5px solid transparent; }"
            "QListWidget::item:hover { background: #F2F2F7; }"
            "QListWidget::item:selected { background: #EBF3FD; border: 1.5px solid #0071E3; color: #0071E3; font-weight: 600; }"
        )
        self._pending: List[int] = []
        self._timer = QTimer(self)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._render_some)
        self._sync = False
        self.itemClicked.connect(self._clicked)
        document.changed.connect(self._on_changed)

    # ---------- 内容 ----------

    def _on_changed(self, pages) -> None:
        doc = self.document.doc
        if pages is None or doc is None or self.count() != doc.page_count:
            self._rebuild()
        else:
            for i in pages:
                if i not in self._pending:
                    self._pending.insert(0, i)
            self._timer.start()

    def _placeholder(self, w: float, h: float) -> QIcon:
        pm = QPixmap(int(THUMB_W), int(THUMB_W * h / max(w, 1)))
        pm.fill(QColor("white"))
        return _icon(pm)

    def _rebuild(self) -> None:
        current = self.currentRow()
        self.clear()
        doc = self.document.doc
        self._pending = []
        if doc is None:
            return
        for i in range(doc.page_count):
            r = doc[i].rect
            item = QListWidgetItem(self._placeholder(r.width, r.height), str(i + 1))
            item.setTextAlignment(Qt.AlignHCenter)
            self.addItem(item)
        self._pending = list(range(doc.page_count))
        self._timer.start()
        if 0 <= current < self.count():
            self.set_current(current)

    def _render_some(self) -> None:
        doc = self.document.doc
        if doc is None or not self._pending:
            self._timer.stop()
            return
        for _ in range(4):
            if not self._pending:
                break
            i = self._pending.pop(0)
            if i >= self.count() or i >= doc.page_count:
                continue
            page = doc[i]
            scale = THUMB_W / max(page.rect.width, 1)
            self.item(i).setIcon(_icon(render_page(page, scale * self.devicePixelRatioF())))
        if not self._pending:
            self._timer.stop()

    # ---------- 选择与跳转 ----------

    def set_current(self, index: int) -> None:
        if not (0 <= index < self.count()):
            return
        self._sync = True
        if index not in self.selected_pages() or len(self.selected_pages()) <= 1:
            self.setCurrentRow(index)
        self.scrollToItem(self.item(index))
        self._sync = False

    def _clicked(self, item) -> None:
        if not self._sync:
            self.pageClicked.emit(self.row(item))

    def selected_pages(self) -> List[int]:
        return sorted(self.row(it) for it in self.selectedItems())

    # ---------- 拖动排序 ----------

    def dropEvent(self, event) -> None:
        if event.source() is not self:
            event.ignore()
            return
        moving = self.selected_pages()
        idx = self.indexAt(event.pos())
        if idx.isValid():
            rect = self.visualRect(idx)
            dest = idx.row() + (1 if event.pos().y() > rect.center().y() else 0)
        else:
            dest = self.count()
        event.setDropAction(Qt.IgnoreAction)
        event.accept()
        if moving:
            QTimer.singleShot(0, lambda: self.movePagesRequested.emit(moving, dest))

    def contextMenuEvent(self, event) -> None:
        item = self.itemAt(event.pos())
        if item is not None and not item.isSelected():
            self.setCurrentItem(item)
        menu = QMenu(self)
        for act in self.context_actions():
            if act is None:
                menu.addSeparator()
            else:
                menu.addAction(act)
        menu.exec_(event.globalPos())
