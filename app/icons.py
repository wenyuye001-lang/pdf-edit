"""Apple SF Symbols 风格的内置矢量图标库：2x HiDPI 抗锯齿绘制，
线条纤细克制，支持普通态、Apple 蓝选中态、禁用态和自定义纯色（如蓝色主按钮上的白色图标）。"""
from __future__ import annotations

import os
import tempfile
from typing import Dict, Optional

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap

_ICON_CACHE: Dict[str, QIcon] = {}
_ARROW_PATHS: Dict[str, str] = {}

COLOR_NORMAL = QColor("#1D1D1F")
COLOR_ACTIVE = QColor("#0071E3")
COLOR_DISABLED = QColor("#AEAEB2")


def _draw_glyph(p: QPainter, name: str, color: QColor) -> None:
    pen = QPen(color, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)

    if name == "open":
        path = QPainterPath()
        path.moveTo(2.6, 5.8)
        path.lineTo(7.6, 5.8)
        path.lineTo(9.4, 7.6)
        path.lineTo(17.4, 7.6)
        path.lineTo(17.4, 15.4)
        path.lineTo(2.6, 15.4)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "save":
        p.drawRoundedRect(QRectF(3.2, 3.2, 13.6, 13.6), 2.5, 2.5)
        p.drawRect(QRectF(6.2, 3.2, 7.0, 4.4))
        p.drawRoundedRect(QRectF(5.8, 11.2, 8.4, 5.6), 1.0, 1.0)

    elif name == "undo":
        path = QPainterPath()
        path.moveTo(6.6, 5.8)
        path.lineTo(3.6, 8.8)
        path.lineTo(6.6, 11.8)
        p.drawPath(path)
        arc = QPainterPath()
        arc.moveTo(4.0, 8.8)
        arc.lineTo(12.2, 8.8)
        arc.cubicTo(15.8, 8.8, 16.2, 14.6, 12.2, 14.6)
        arc.lineTo(9.2, 14.6)
        p.drawPath(arc)

    elif name == "redo":
        path = QPainterPath()
        path.moveTo(13.4, 5.8)
        path.lineTo(16.4, 8.8)
        path.lineTo(13.4, 11.8)
        p.drawPath(path)
        arc = QPainterPath()
        arc.moveTo(16.0, 8.8)
        arc.lineTo(7.8, 8.8)
        arc.cubicTo(4.2, 8.8, 3.8, 14.6, 7.8, 14.6)
        arc.lineTo(10.8, 14.6)
        p.drawPath(arc)

    elif name == "zoom_in":
        p.drawEllipse(QRectF(3.2, 3.2, 10.2, 10.2))
        p.drawLine(QPointF(12.2, 12.2), QPointF(16.6, 16.6))
        p.drawLine(QPointF(8.3, 6.0), QPointF(8.3, 10.6))
        p.drawLine(QPointF(6.0, 8.3), QPointF(10.6, 8.3))

    elif name == "zoom_out":
        p.drawEllipse(QRectF(3.2, 3.2, 10.2, 10.2))
        p.drawLine(QPointF(12.2, 12.2), QPointF(16.6, 16.6))
        p.drawLine(QPointF(6.0, 8.3), QPointF(10.6, 8.3))

    elif name == "sidebar":
        p.drawRoundedRect(QRectF(2.6, 3.6, 14.8, 12.8), 2.4, 2.4)
        p.drawLine(QPointF(7.2, 3.6), QPointF(7.2, 16.4))
        p.drawLine(QPointF(4.4, 6.8), QPointF(5.6, 6.8))
        p.drawLine(QPointF(4.4, 9.6), QPointF(5.6, 9.6))

    elif name == "select":
        path = QPainterPath()
        path.moveTo(5.2, 3.2)
        path.lineTo(5.2, 15.2)
        path.lineTo(8.5, 12.2)
        path.lineTo(11.1, 16.8)
        path.lineTo(13.0, 15.8)
        path.lineTo(10.4, 11.4)
        path.lineTo(14.8, 11.2)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "hand":
        path = QPainterPath()
        path.moveTo(7.6, 10.0)
        path.lineTo(7.6, 5.2)
        path.arcTo(QRectF(7.6, 4.2, 2.0, 2.0), 180, -180)
        path.lineTo(9.6, 9.0)
        path.lineTo(9.6, 4.2)
        path.arcTo(QRectF(9.6, 3.2, 2.0, 2.0), 180, -180)
        path.lineTo(11.6, 9.0)
        path.lineTo(11.6, 5.0)
        path.arcTo(QRectF(11.6, 4.0, 2.0, 2.0), 180, -180)
        path.lineTo(13.6, 9.6)
        path.lineTo(13.6, 7.0)
        path.arcTo(QRectF(13.6, 6.0, 2.0, 2.0), 180, -180)
        path.lineTo(15.6, 12.0)
        path.cubicTo(15.6, 15.2, 13.4, 16.8, 10.4, 16.8)
        path.cubicTo(7.6, 16.8, 6.4, 15.0, 5.2, 12.4)
        path.lineTo(4.0, 10.4)
        path.cubicTo(3.5, 9.5, 4.5, 8.6, 5.4, 9.4)
        path.lineTo(7.6, 11.0)
        p.drawPath(path)

    elif name == "highlight":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 204, 0, 175))
        p.drawRoundedRect(QRectF(3.0, 14.6, 14.0, 2.6), 1.3, 1.3)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(12.2, 3.4)
        path.lineTo(15.8, 7.0)
        path.lineTo(9.2, 13.6)
        path.lineTo(5.6, 13.6)
        path.lineTo(5.6, 10.0)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "underline":
        p.drawLine(QPointF(6.2, 4.2), QPointF(6.2, 10.2))
        p.drawLine(QPointF(13.8, 4.2), QPointF(13.8, 10.2))
        arc = QPainterPath()
        arc.moveTo(6.2, 9.8)
        arc.cubicTo(6.2, 14.2, 13.8, 14.2, 13.8, 9.8)
        p.drawPath(arc)
        p.drawLine(QPointF(4.4, 16.2), QPointF(15.6, 16.2))

    elif name == "strikeout":
        arc = QPainterPath()
        arc.moveTo(13.6, 6.2)
        arc.cubicTo(13.4, 3.8, 6.6, 3.8, 6.6, 7.0)
        arc.cubicTo(6.6, 10.0, 13.6, 9.8, 13.6, 13.0)
        arc.cubicTo(13.6, 16.2, 6.6, 16.2, 6.4, 13.6)
        p.drawPath(arc)
        p.drawLine(QPointF(3.6, 10.0), QPointF(16.4, 10.0))

    elif name == "ink":
        path = QPainterPath()
        path.moveTo(13.6, 3.6)
        path.lineTo(16.4, 6.4)
        path.lineTo(7.4, 15.4)
        path.lineTo(3.8, 16.2)
        path.lineTo(4.6, 12.6)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(11.4, 5.8), QPointF(14.2, 8.6))

    elif name == "rect":
        p.drawRoundedRect(QRectF(3.4, 4.6, 13.2, 10.8), 2.2, 2.2)

    elif name == "ellipse":
        p.drawEllipse(QRectF(3.2, 4.6, 13.6, 10.8))

    elif name == "arrow":
        p.drawLine(QPointF(4.2, 15.8), QPointF(15.4, 4.6))
        p.drawLine(QPointF(9.6, 4.6), QPointF(15.4, 4.6))
        p.drawLine(QPointF(15.4, 4.6), QPointF(15.4, 10.4))

    elif name == "line":
        p.drawLine(QPointF(4.2, 15.8), QPointF(15.8, 4.2))

    elif name == "note":
        path = QPainterPath()
        path.moveTo(3.6, 3.6)
        path.lineTo(16.4, 3.6)
        path.lineTo(16.4, 12.4)
        path.lineTo(12.4, 16.4)
        path.lineTo(3.6, 16.4)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(12.4, 16.4), QPointF(12.4, 12.4))
        p.drawLine(QPointF(12.4, 12.4), QPointF(16.4, 12.4))
        p.drawLine(QPointF(6.5, 7.6), QPointF(13.4, 7.6))
        p.drawLine(QPointF(6.5, 10.6), QPointF(10.8, 10.6))

    elif name == "add_text":
        dashed = QPen(color, 1.25, Qt.DashLine, Qt.RoundCap)
        p.setPen(dashed)
        p.drawRoundedRect(QRectF(2.6, 3.2, 14.8, 13.6), 2.4, 2.4)
        p.setPen(pen)
        p.drawLine(QPointF(6.8, 6.8), QPointF(13.2, 6.8))
        p.drawLine(QPointF(10.0, 6.8), QPointF(10.0, 13.6))

    elif name == "edit_text":
        p.drawLine(QPointF(4.0, 5.8), QPointF(11.0, 5.8))
        p.drawLine(QPointF(7.5, 5.8), QPointF(7.5, 14.4))
        path = QPainterPath()
        path.moveTo(14.8, 8.2)
        path.lineTo(17.0, 10.4)
        path.lineTo(12.2, 15.2)
        path.lineTo(10.0, 15.8)
        path.lineTo(10.6, 13.6)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "stamp":
        path = QPainterPath()
        path.moveTo(3.6, 12.4)
        path.cubicTo(5.6, 5.6, 8.0, 5.6, 8.0, 11.4)
        path.cubicTo(8.0, 14.4, 10.5, 7.6, 12.2, 10.4)
        path.cubicTo(13.2, 12.4, 15.0, 9.6, 16.4, 11.0)
        p.drawPath(path)
        p.drawLine(QPointF(3.2, 15.8), QPointF(16.8, 15.8))

    elif name == "rotate_left":
        arc = QPainterPath()
        arc.moveTo(6.0, 6.2)
        arc.cubicTo(9.0, 3.4, 15.4, 4.6, 15.4, 10.0)
        arc.cubicTo(15.4, 14.4, 11.0, 16.6, 7.0, 15.0)
        p.drawPath(arc)
        p.drawLine(QPointF(5.5, 3.6), QPointF(5.5, 7.0))
        p.drawLine(QPointF(5.5, 7.0), QPointF(8.8, 7.0))

    elif name == "rotate_right":
        arc = QPainterPath()
        arc.moveTo(14.0, 6.2)
        arc.cubicTo(11.0, 3.4, 4.6, 4.6, 4.6, 10.0)
        arc.cubicTo(4.6, 14.4, 9.0, 16.6, 13.0, 15.0)
        p.drawPath(arc)
        p.drawLine(QPointF(14.5, 3.6), QPointF(14.5, 7.0))
        p.drawLine(QPointF(14.5, 7.0), QPointF(11.2, 7.0))

    elif name == "prev":
        p.drawLine(QPointF(6.0, 11.8), QPointF(10.0, 7.8))
        p.drawLine(QPointF(10.0, 7.8), QPointF(14.0, 11.8))

    elif name == "next":
        p.drawLine(QPointF(6.0, 8.2), QPointF(10.0, 12.2))
        p.drawLine(QPointF(10.0, 12.2), QPointF(14.0, 8.2))

    elif name == "close":
        p.drawLine(QPointF(6.0, 6.0), QPointF(14.0, 14.0))
        p.drawLine(QPointF(14.0, 6.0), QPointF(6.0, 14.0))

    elif name == "pdf_badge":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1D1D1F"))
        p.drawRoundedRect(QRectF(1.2, 1.2, 17.6, 17.6), 4.6, 4.6)
        p.setPen(QColor("#FFFFFF"))
        f = QFont("Arial", 6)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(1.2, 1.2, 17.6, 17.6), Qt.AlignCenter, "PDF")


def _render_pixmap(name: str, color: QColor, size: int = 18) -> QPixmap:
    dpr = 2.0
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(dpr)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.TextAntialiasing, True)
    scale = size / 20.0
    if abs(scale - 1.0) > 1e-3:
        p.scale(scale, scale)
    _draw_glyph(p, name, color)
    p.end()
    return pm


def get_icon(name: str, size: int = 18, color: Optional[str] = None) -> QIcon:
    """获取高清矢量图标。传入 color（如 '#FFFFFF'）则生成纯色图标。"""
    key = "%s:%d:%s" % (name, size, color or "")
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    icon = QIcon()
    if color:
        pm = _render_pixmap(name, QColor(color), size)
        icon.addPixmap(pm, QIcon.Normal, QIcon.Off)
        icon.addPixmap(pm, QIcon.Normal, QIcon.On)
        icon.addPixmap(pm, QIcon.Active, QIcon.Off)
    else:
        normal = _render_pixmap(name, COLOR_NORMAL, size)
        active = _render_pixmap(name, COLOR_ACTIVE, size)
        disabled = _render_pixmap(name, COLOR_DISABLED, size)
        icon.addPixmap(normal, QIcon.Normal, QIcon.Off)
        icon.addPixmap(active, QIcon.Normal, QIcon.On)
        icon.addPixmap(active, QIcon.Active, QIcon.On)
        icon.addPixmap(disabled, QIcon.Disabled, QIcon.Off)
        icon.addPixmap(disabled, QIcon.Disabled, QIcon.On)
    _ICON_CACHE[key] = icon
    return icon


def ensure_ui_arrows() -> Dict[str, str]:
    """生成用于 QComboBox / QSpinBox QSS 的高清小箭头 PNG，返回正斜杠路径字典。"""
    if _ARROW_PATHS:
        return _ARROW_PATHS
    cache_dir = os.path.join(tempfile.gettempdir(), "pdf_edit_apple_ui_v1")
    os.makedirs(cache_dir, exist_ok=True)
    specs = {
        "down": (20, 20, "#6E6E73", [(5.0, 7.5), (10.0, 12.5), (15.0, 7.5)]),
        "down_disabled": (20, 20, "#C7C7CC", [(5.0, 7.5), (10.0, 12.5), (15.0, 7.5)]),
        "up_sm": (16, 12, "#6E6E73", [(4.0, 8.2), (8.0, 4.0), (12.0, 8.2)]),
        "down_sm": (16, 12, "#6E6E73", [(4.0, 3.8), (8.0, 8.0), (12.0, 3.8)]),
        "up_sm_dis": (16, 12, "#C7C7CC", [(4.0, 8.2), (8.0, 4.0), (12.0, 8.2)]),
        "down_sm_dis": (16, 12, "#C7C7CC", [(4.0, 3.8), (8.0, 8.0), (12.0, 3.8)]),
    }
    for key, (w, h, col, pts) in specs.items():
        path = os.path.join(cache_dir, key + ".png")
        pm = QPixmap(w, h)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(QColor(col), 2.1, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.drawLine(QPointF(*pts[0]), QPointF(*pts[1]))
        p.drawLine(QPointF(*pts[1]), QPointF(*pts[2]))
        p.end()
        pm.save(path, "PNG")
        _ARROW_PATHS[key] = path.replace("\\", "/")
    return _ARROW_PATHS
