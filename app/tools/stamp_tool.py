"""签名和图片：拖出一个框放图片（保持比例），或者单击按默认大小放置。"""
from __future__ import annotations

from typing import Optional

import fitz
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QBrush, QColor
from PyQt5.QtWidgets import QGraphicsRectItem

from app.ops import annots
from app.page_view import qrect
from app.tools.base import Tool, cosmetic_pen

DEFAULT_WIDTH = 140.0


class StampTool(Tool):
    name = "stamp"
    cursor = Qt.CrossCursor

    def __init__(self, ctx):
        super().__init__(ctx)
        self.page: Optional[int] = None
        self.start: Optional[fitz.Point] = None
        self.preview = None
        self._rect: Optional[fitz.Rect] = None

    def activate(self) -> None:
        self.status("签名/图片：单击放置，或者拖出一个框来确定大小。换签名请点工具栏“选择签名”。")

    def clear_overlays(self) -> None:
        self.view.remove_overlay(self.preview)
        self.preview = None

    def forget_overlays(self) -> None:
        self.preview = None
        self.page = None

    def _aspect(self) -> float:
        w, h = annots.image_size(self.settings.stamp_image)
        return h / float(w) if w else 1.0

    def _display_rect(self, page, a: "fitz.Point", b: "fitz.Point") -> "fitz.Rect":
        """由起点和终点（PDF 坐标）算出保持图片比例的显示坐标矩形。"""
        m = page.rotation_matrix
        da, db = a * m, b * m
        aspect = self._aspect()
        w = abs(db.x - da.x)
        if w < 4:  # 单击：默认大小，以点击位置为中心
            w = DEFAULT_WIDTH
            h = w * aspect
            return fitz.Rect(da.x - w / 2, da.y - h / 2, da.x + w / 2, da.y + h / 2)
        h = w * aspect
        x0 = min(da.x, db.x)
        y0 = da.y if db.y >= da.y else da.y - h
        return fitz.Rect(x0, y0, x0 + w, y0 + h)

    def press(self, index, pt, event) -> None:
        if not self.settings.stamp_image:
            self.ctx.choose_signature()
            if not self.settings.stamp_image:
                return
        self.page, self.start = index, pt

    def drag(self, index, pt, event) -> None:
        if self.page is None:
            return
        page = self.document.page(self.page)
        rect = self._display_rect(page, self.start, pt) * page.derotation_matrix
        self.clear_overlays()
        item = QGraphicsRectItem(qrect(rect))
        item.setPen(cosmetic_pen(QColor(200, 0, 0), 1.5, Qt.DashLine))
        item.setBrush(QBrush(QColor(200, 0, 0, 25)))
        self.preview = self.view.add_overlay(self.page, item)

    def release(self, index, pt, event) -> None:
        if self.page is None:
            return
        page_index, start = self.page, self.start
        self.clear_overlays()
        self.page = None
        page = self.document.page(page_index)
        rect = self._display_rect(page, start, pt)
        with self.document.edit("插入签名/图片", pages=[page_index]):
            annots.insert_image(self.document.page(page_index), rect, self.settings.stamp_image)
        self.status("已放置。放错了可以按 Ctrl+Z 撤销。")
