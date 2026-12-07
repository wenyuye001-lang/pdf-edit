"""添加文字、修改文字时用的输入框。"""
from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QHBoxLayout,
                             QLabel, QLineEdit, QPlainTextEdit, QShortcut, QVBoxLayout)

from app import fonts
from app.dialogs.widgets import ColorButton, FontCombo, qt_font_for


class TextDialog(QDialog):
    def __init__(self, parent, title: str, text: str = "", font_key: Optional[str] = None,
                 size: float = 14.0, color=(0, 0, 0), bold: bool = False, italic: bool = False,
                 single_line: bool = False, hint: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        if hint:
            tip = QLabel(hint)
            tip.setWordWrap(True)
            tip.setStyleSheet("color: #666;")
            lay.addWidget(tip)
        self.single_line = single_line
        if single_line:
            self.editor = QLineEdit(text)
            self.editor.selectAll()
        else:
            self.editor = QPlainTextEdit(text)
            self.editor.setMinimumHeight(110)
            QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.accept)
        lay.addWidget(self.editor)

        row = QHBoxLayout()
        row.addWidget(QLabel("字体"))
        self.font_combo = FontCombo(font_key)
        row.addWidget(self.font_combo, 1)
        row.addWidget(QLabel("字号"))
        self.size_spin = QDoubleSpinBox()
        self.size_spin.setRange(4, 400)
        self.size_spin.setDecimals(1)
        self.size_spin.setValue(size)
        row.addWidget(self.size_spin)
        self.color_btn = ColorButton(color)
        row.addWidget(self.color_btn)
        self.bold_cb = QCheckBox("粗体")
        self.bold_cb.setChecked(bold)
        self.italic_cb = QCheckBox("斜体")
        self.italic_cb.setChecked(italic)
        row.addWidget(self.bold_cb)
        row.addWidget(self.italic_cb)
        lay.addLayout(row)

        self.note = QLabel()
        self.note.setStyleSheet("color: #a60;")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("确定")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        self.font_combo.currentIndexChanged.connect(self._update_font)
        self.size_spin.valueChanged.connect(self._update_font)
        if single_line:
            self.editor.textChanged.connect(self._update_font)
        else:
            self.editor.textChanged.connect(self._update_font)
        self._update_font()
        self.editor.setFocus()

    def text(self) -> str:
        return self.editor.text() if self.single_line else self.editor.toPlainText()

    def _update_font(self, *_args) -> None:
        spec = self.font_combo.spec()
        self.editor.setFont(qt_font_for(spec, self.size_spin.value()))
        latin = spec.kind == "base14"
        self.bold_cb.setEnabled(latin)
        self.italic_cb.setEnabled(latin)
        if latin and fonts.needs_cjk(self.text()):
            self.note.setText("西文字体写不了中文，写入时会自动换成中文字体。")
        elif not latin:
            self.note.setText("中文字体没有单独的粗体、斜体。")
        else:
            self.note.setText("")

    def values(self) -> dict:
        spec = self.font_combo.spec()
        latin = spec.kind == "base14"
        return dict(
            text=self.text(),
            spec=spec,
            size=self.size_spin.value(),
            color=self.color_btn.color(),
            bold=self.bold_cb.isChecked() and latin,
            italic=self.italic_cb.isChecked() and latin,
        )
