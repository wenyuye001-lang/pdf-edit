"""画笔和形状：手写、矩形、椭圆、直线、箭头。"""
from __future__ import annotations

import math
from typing import List, Optional

import fitz
from PyQt5.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt5.QtGui import QPainterPath, QPen
from PyQt5.QtWidgets import (QGraphicsEllipseItem, QGraphicsLineItem, QGraphicsPathItem,
                             QGraphicsRectItem)

from app.ops import annots
from app.tools.base import Tool, qcolor

NAMES = {"ink": "画笔", "rect": "矩形", "ellipse": "椭圆", "line": "直线", "arrow": "箭头"}


class DrawTool(Tool):
    cursor = Qt.CrossCursor

    def __init__(self, ctx, mode: str):
        super().__init__(ctx)
        self.mode = mode
        self.name = mode
        self.page: Optional[int] = None
        self.start: Optional[fitz.Point] = None
        self.points: List[fitz.Point] = []
        self.preview = None

    def activate(self) -> None:
        self.status("%s：在页面上按住鼠标拖动。颜色和线宽在工具栏右侧设置。" % NAMES[self.mode])

    def clear_overlays(self) -> None:
        self.view.remove_overlay(self.preview)
        self.preview = None

    def forget_overlays(self) -> None:
        self.preview = None
        self.page = None

    def _pen(self) -> QPen:
        pen = QPen(qcolor(self.settings.color), self.settings.line_width)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        return pen

    def press(self, index, pt, event) -> None:
        self.clear_overlays()
        self.page = index
        self.start = pt
        self.points = [pt]

    def drag(self, index, pt, event) -> None:
        if self.page is None:
            return
        self.points.append(pt)
        self.clear_overlays()
        s = self.start
        if self.mode == "ink":
            path = QPainterPath(QPointF(self.points[0].x, self.points[0].y))
            for p in self.points[1:]:
                path.lineTo(p.x, p.y)
            item = QGraphicsPathItem(path)
        elif self.mode == "rect":
            item = QGraphicsRectItem(QRectF(QPointF(s.x, s.y), QPointF(pt.x, pt.y)).normalized())
        elif self.mode == "ellipse":
            item = QGraphicsEllipseItem(QRectF(QPointF(s.x, s.y), QPointF(pt.x, pt.y)).normalized())
        else:
            item = QGraphicsLineItem(QLineF(s.x, s.y, pt.x, pt.y))
        item.setPen(self._pen())
        self.preview = self.view.add_overlay(index, item)

    def release(self, index, pt, event) -> None:
        if self.page is None:
            return
        page_index, start = self.page, self.start
        points = self.points + [pt]
        self.clear_overlays()
        self.page = None
        if math.hypot(pt.x - start.x, pt.y - start.y) < 3 and self.mode != "ink":
            return
        if self.mode == "ink" and len(points) < 2:
            return
        color, width = self.settings.color, self.settings.line_width
        with self.document.edit("添加%s" % NAMES[self.mode], pages=[page_index]):
            page = self.document.page(page_index)
            if self.mode == "ink":
                annots.add_ink(page, points, color, width)
            else:
                annots.add_shape(page, self.mode, start, pt, color, width)
