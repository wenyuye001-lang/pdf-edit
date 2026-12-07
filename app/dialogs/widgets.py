"""公共小部件。"""
from __future__ import annotations

from typing import Dict, Optional

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontDatabase
from PyQt5.QtWidgets import QColorDialog, QComboBox, QPushButton

from app import fonts


class ColorButton(QPushButton):
    """显示当前颜色的按钮，点击弹出颜色选择。颜色用 0~1 的 RGB 元组。"""

    colorChanged = pyqtSignal(tuple)

    def __init__(self, color=(0.0, 0.0, 0.0), parent=None, title="选择颜色"):
        super().__init__(parent)
        self._title = title
        self.setFixedWidth(48)
        self.set_color(color)
        self.clicked.connect(self._pick)

    def color(self) -> tuple:
        return self._color

    def set_color(self, color) -> None:
        self._color = tuple(float(c) for c in color[:3])
        q = QColor(*[int(c * 255) for c in self._color])
        self.setStyleSheet("QPushButton { background-color: %s; border: 1px solid #888; min-height: 20px; }" % q.name())
        self.setToolTip("颜色：%s" % q.name())

    def _pick(self) -> None:
        q = QColorDialog.getColor(QColor(*[int(c * 255) for c in self._color]), self, self._title)
        if q.isValid():
            self.set_color((q.redF(), q.greenF(), q.blueF()))
            self.colorChanged.emit(self._color)


class FontCombo(QComboBox):
    """可选字体下拉框（系统中文字体、内置中文字体、西文标准字体）。"""

    def __init__(self, key: Optional[str] = None, parent=None):
        super().__init__(parent)
        for spec in fonts.available_fonts():
            self.addItem(spec.label, spec.key)
        self.set_key(key or fonts.default_cjk().key)

    def set_key(self, key: str) -> None:
        i = self.findData(key)
        if i >= 0:
            self.setCurrentIndex(i)

    def spec(self) -> "fonts.FontSpec":
        return fonts.font_by_key(self.currentData())


_qt_families: Dict[str, str] = {}


def qt_font_for(spec: "fonts.FontSpec", point_size: float) -> QFont:
    """尽量用同一个字体在界面上预览文字。"""
    family = ""
    if spec.kind == "file" and spec.path:
        if spec.path not in _qt_families:
            fid = QFontDatabase.addApplicationFont(spec.path)
            fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
            _qt_families[spec.path] = fams[0] if fams else ""
        family = _qt_families[spec.path]
    elif spec.kind == "base14":
        family = {"helv": "Arial", "tiro": "Times New Roman", "cour": "Courier New"}[spec.base14]
    f = QFont(family) if family else QFont()
    f.setPointSizeF(max(9.0, min(point_size, 28.0)))
    return f
