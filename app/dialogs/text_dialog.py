"""添加文字、修改文字时用的输入框：支持完整排版格式（字体、字号、颜色、粗体/斜体/下划线/删除线、
对齐、行距、自动换行与宽度），粘贴文本完整保留不丢字，实时预览格式。"""
from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QFont, QKeySequence, QTextBlockFormat, QTextCursor
from PyQt5.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QDialog, QDialogButtonBox,
                             QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QShortcut,
                             QTextEdit, QToolButton, QVBoxLayout)

from app import fonts
from app.dialogs.widgets import ColorButton, FontCombo, qt_font_for
from app.ops import textbox

_BTN_STYLE = (
    "QToolButton { padding: 4px 8px; border: 1px solid transparent; border-radius: 6px; "
    "background: transparent; color: #1D1D1F; min-height: 20px; }"
    "QToolButton:hover { background: #F2F2F7; }"
    "QToolButton:checked { background: #EBF3FD; border: 1px solid #B6D7FA; color: #0071E3; }"
)


def _vdiv() -> QFrame:
    d = QFrame()
    d.setFixedSize(1, 18)
    d.setStyleSheet("background-color: #E5E5EA; border: none;")
    return d


def _style_button(text: str, tip: str, checkable: bool = True, bold: bool = False,
                  italic: bool = False, underline: bool = False, strikeout: bool = False,
                  shortcut: Optional[str] = None, square: bool = False) -> QToolButton:
    btn = QToolButton()
    btn.setObjectName("fmtBtn")
    btn.setText(text)
    btn.setToolTip(tip)
    btn.setCheckable(checkable)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setStyleSheet(_BTN_STYLE)
    if square:
        btn.setFixedSize(30, 28)
    f = QFont(btn.font())
    f.setBold(bold)
    f.setItalic(italic)
    f.setUnderline(underline)
    f.setStrikeOut(strikeout)
    btn.setFont(f)
    if shortcut:
        btn.setShortcut(QKeySequence(shortcut))
    return btn


class _PlainPasteTextEdit(QTextEdit):
    """纯文本多行编辑框：粘贴任意富文本/网页/Word内容时转为干净纯文本，绝不丢字或破坏排版。"""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self.setAcceptRichText(False)
        self.setTabChangesFocus(False)
        self.setPlainText(fonts.normalize_text(text))

    def insertFromMimeData(self, source) -> None:
        if source is not None and source.hasText():
            clean = fonts.normalize_text(source.text())
            if clean:
                self.insertPlainText(clean)
            return
        super().insertFromMimeData(source)


class _SingleLinePasteEdit(QLineEdit):
    """单行编辑框：粘贴多行内容时把换行转成空格，避免 Qt 默认截断第一行后面的文字。"""

    def keyPressEvent(self, event) -> None:
        if event.matches(QKeySequence.Paste):
            clip = QApplication.clipboard().text()
            if clip:
                clean = fonts.normalize_text(clip).replace("\n", " ")
                self.insert(clean)
                return
        super().keyPressEvent(event)


class TextDialog(QDialog):
    def __init__(self, parent, title: str, text: str = "", font_key: Optional[str] = None,
                 size: float = 14.0, color=(0, 0, 0), bold: bool = False, italic: bool = False,
                 underline: bool = False, strikeout: bool = False, align: str = "left",
                 line_height: float = textbox.LINE_HEIGHT, wrap_width: Optional[float] = None,
                 default_wrap_width: Optional[float] = None,
                 single_line: bool = False, hint: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.single_line = single_line
        self._align = align if align in textbox.ALIGNMENTS else "left"
        self._updating_block = False

        if single_line:
            self.setMinimumWidth(560)
        else:
            self.setMinimumSize(620, 360)
            self.resize(680, 460)
            self.setSizeGripEnabled(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)
        if hint:
            tip = QLabel(hint)
            tip.setWordWrap(True)
            tip.setStyleSheet("color: #6E6E73; font-size: 12px;")
            lay.addWidget(tip)

        # ---- 格式工具栏卡片 ----
        fmt_bar = QFrame()
        fmt_bar.setObjectName("fmtBar")
        fmt_lay = QVBoxLayout(fmt_bar)
        fmt_lay.setContentsMargins(12, 10, 12, 10)
        fmt_lay.setSpacing(8)

        # 第 1 行：字体、字号、颜色、粗体/斜体/下划线/删除线
        row1 = QHBoxLayout()
        row1.setSpacing(8)
        lbl_f = QLabel("字体")
        lbl_f.setStyleSheet("color: #6E6E73;")
        row1.addWidget(lbl_f)
        self.font_combo = FontCombo(font_key)
        self.font_combo.setMinimumWidth(160)
        row1.addWidget(self.font_combo, 1)

        lbl_s = QLabel("字号")
        lbl_s.setStyleSheet("color: #6E6E73;")
        row1.addWidget(lbl_s)
        self.size_spin = QDoubleSpinBox()
        self.size_spin.setRange(4, 400)
        self.size_spin.setDecimals(1)
        self.size_spin.setSingleStep(1.0)
        self.size_spin.setValue(size)
        self.size_spin.setFixedWidth(88)
        row1.addWidget(self.size_spin)

        lbl_c = QLabel("颜色")
        lbl_c.setStyleSheet("color: #6E6E73;")
        row1.addWidget(lbl_c)
        self.color_btn = ColorButton(color, title="文字颜色")
        row1.addWidget(self.color_btn)

        row1.addWidget(_vdiv())

        self.bold_btn = _style_button("B", "粗体 (Ctrl+B)", bold=True, shortcut="Ctrl+B", square=True)
        self.bold_btn.setChecked(bold)
        self.italic_btn = _style_button("I", "斜体 (Ctrl+I)", italic=True, shortcut="Ctrl+I", square=True)
        self.italic_btn.setChecked(italic)
        row1.addWidget(self.bold_btn)
        row1.addWidget(self.italic_btn)

        self.underline_btn = _style_button("U", "下划线 (Ctrl+U)", underline=True, shortcut="Ctrl+U", square=True)
        self.underline_btn.setChecked(underline)
        self.strikeout_btn = _style_button("S", "删除线", strikeout=True, square=True)
        self.strikeout_btn.setChecked(strikeout)
        if not single_line:
            row1.addWidget(self.underline_btn)
            row1.addWidget(self.strikeout_btn)
        fmt_lay.addLayout(row1)

        # 第 2 行（多行文字框）：对齐、行距、自动换行与宽度
        self.align_group = QButtonGroup(self)
        self.align_group.setExclusive(True)
        self.align_btns = {}
        self.line_height_spin = QDoubleSpinBox()
        self.line_height_spin.setRange(0.8, 3.0)
        self.line_height_spin.setDecimals(2)
        self.line_height_spin.setSingleStep(0.1)
        self.line_height_spin.setSuffix(" 倍")
        self.line_height_spin.setValue(max(0.8, min(float(line_height), 3.0)))
        self.line_height_spin.setFixedWidth(108)

        self.wrap_cb = QCheckBox("自动换行")
        self.wrap_spin = QDoubleSpinBox()
        self.wrap_spin.setRange(textbox.MIN_WRAP_WIDTH, 2000.0)
        self.wrap_spin.setDecimals(0)
        self.wrap_spin.setSingleStep(20.0)
        self.wrap_spin.setSuffix(" pt")
        self.wrap_spin.setFixedWidth(108)

        init_w = wrap_width if (wrap_width and wrap_width > 0) else (default_wrap_width or 360.0)
        self.wrap_spin.setValue(max(textbox.MIN_WRAP_WIDTH, float(init_w)))
        self.wrap_cb.setChecked(wrap_width is not None and wrap_width > 0 or (not text and default_wrap_width is not None))
        self.wrap_spin.setEnabled(self.wrap_cb.isChecked())

        if not single_line:
            hsep = QFrame()
            hsep.setFixedHeight(1)
            hsep.setStyleSheet("background-color: #F2F2F7; border: none;")
            fmt_lay.addWidget(hsep)

            row2 = QHBoxLayout()
            row2.setSpacing(6)
            lbl_al = QLabel("对齐")
            lbl_al.setStyleSheet("color: #6E6E73;")
            row2.addWidget(lbl_al)
            for key, label in (("left", "左对齐"), ("center", "居中"), ("right", "右对齐")):
                b = _style_button(label, label)
                self.align_group.addButton(b)
                self.align_btns[key] = b
                b.setChecked(key == self._align)
                b.clicked.connect(lambda _c=False, k=key: self._set_align(k))
                row2.addWidget(b)

            row2.addSpacing(4)
            row2.addWidget(_vdiv())
            row2.addSpacing(4)

            lbl_lh = QLabel("行距")
            lbl_lh.setStyleSheet("color: #6E6E73;")
            row2.addWidget(lbl_lh)
            row2.addWidget(self.line_height_spin)

            row2.addSpacing(4)
            row2.addWidget(_vdiv())
            row2.addSpacing(4)

            row2.addWidget(self.wrap_cb)
            lbl_w = QLabel("宽度")
            lbl_w.setStyleSheet("color: #6E6E73;")
            row2.addWidget(lbl_w)
            row2.addWidget(self.wrap_spin)
            row2.addStretch(1)
            fmt_lay.addLayout(row2)

        lay.addWidget(fmt_bar)

        # ---- 编辑区域 ----
        if single_line:
            self.editor = _SingleLinePasteEdit(fonts.normalize_text(text).replace("\n", " "))
            self.editor.setMinimumHeight(34)
            self.editor.selectAll()
            lay.addWidget(self.editor)
        else:
            self.editor = _PlainPasteTextEdit(text)
            self.editor.setMinimumHeight(180)
            self.editor.setPlaceholderText("在此输入或粘贴文字…（支持多行，粘贴内容将完整保留；确定后可在页面上拖动边角调整自动换行）")
            lay.addWidget(self.editor, 1)
            QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.accept)
            QShortcut(QKeySequence("Ctrl+Enter"), self, activated=self.accept)

        # ---- 底部状态提示与按钮 ----
        foot = QHBoxLayout()
        self.stats_label = QLabel()
        self.stats_label.setStyleSheet("color: #666;")
        foot.addWidget(self.stats_label)
        foot.addStretch(1)
        self.note = QLabel()
        self.note.setStyleSheet("color: #a60;")
        foot.addWidget(self.note)
        lay.addLayout(foot)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        ok_btn = buttons.button(QDialogButtonBox.Ok)
        ok_btn.setText("确定")
        ok_btn.setProperty("primary", True)
        ok_btn.setDefault(True)
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        # ---- 信号连接 ----
        self.font_combo.currentIndexChanged.connect(self._update_preview)
        self.size_spin.valueChanged.connect(self._update_preview)
        self.color_btn.colorChanged.connect(self._update_preview)
        self.bold_btn.toggled.connect(self._update_preview)
        self.italic_btn.toggled.connect(self._update_preview)
        self.underline_btn.toggled.connect(self._update_preview)
        self.strikeout_btn.toggled.connect(self._update_preview)
        self.line_height_spin.valueChanged.connect(self._update_preview)
        self.wrap_cb.toggled.connect(self._on_wrap_toggled)
        self.editor.textChanged.connect(self._on_text_changed)

        self._update_preview()
        self._update_stats()
        self.editor.setFocus()

    def _set_align(self, align: str) -> None:
        self._align = align
        self._apply_block_format()

    def _on_wrap_toggled(self, checked: bool) -> None:
        self.wrap_spin.setEnabled(checked)
        if not self.single_line:
            self.editor.setLineWrapMode(QTextEdit.WidgetWidth if checked else QTextEdit.NoWrap)

    def _on_text_changed(self, *_args) -> None:
        if not self._updating_block:
            self._update_stats()
            self._update_note()

    def text(self) -> str:
        raw = self.editor.text() if self.single_line else self.editor.toPlainText()
        return fonts.normalize_text(raw)

    def _apply_block_format(self) -> None:
        if self.single_line or self._updating_block:
            return
        self._updating_block = True
        try:
            align_map = {"left": Qt.AlignLeft, "center": Qt.AlignHCenter, "right": Qt.AlignRight}
            qt_align = align_map.get(self._align, Qt.AlignLeft)
            lh_pct = max(80.0, min(self.line_height_spin.value() * 100.0, 300.0))

            doc = self.editor.document()
            opt = doc.defaultTextOption()
            opt.setAlignment(qt_align)
            doc.setDefaultTextOption(opt)

            # 同步应用到当前所有段落，不产生多余的撤销记录
            cur = self.editor.textCursor()
            pos, anchor = cur.position(), cur.anchor()
            c = QTextCursor(doc)
            c.select(QTextCursor.Document)
            bf = QTextBlockFormat()
            bf.setAlignment(qt_align)
            bf.setLineHeight(lh_pct, QTextBlockFormat.ProportionalHeight)
            c.mergeBlockFormat(bf)
            cur.setPosition(anchor)
            cur.setPosition(pos, QTextCursor.KeepAnchor)
            self.editor.setTextCursor(cur)
        finally:
            self._updating_block = False

    def _update_preview(self, *_args) -> None:
        spec = self.font_combo.spec()
        f = qt_font_for(
            spec,
            self.size_spin.value(),
            bold=self.bold_btn.isChecked(),
            italic=self.italic_btn.isChecked(),
            underline=(not self.single_line and self.underline_btn.isChecked()),
            strikeout=(not self.single_line and self.strikeout_btn.isChecked()),
        )
        self.editor.setFont(f)
        rgb = self.color_btn.color()
        q = QColor(int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255))
        # 若用户选了很浅的颜色（如白色），编辑区用浅灰底便于看清
        lum = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
        bg = "#d8dce0" if lum > 0.88 else "#ffffff"
        if self.single_line:
            self.editor.setStyleSheet("QLineEdit { color: %s; background: %s; padding: 6px 8px; }" % (q.name(), bg))
        else:
            self.editor.setStyleSheet("QTextEdit { color: %s; background: %s; padding: 8px; }" % (q.name(), bg))
            self.editor.setLineWrapMode(QTextEdit.WidgetWidth if self.wrap_cb.isChecked() else QTextEdit.NoWrap)
            self._apply_block_format()
        self._update_note()

    def _update_stats(self) -> None:
        t = self.text()
        chars = len(t.replace("\n", ""))
        lines = t.count("\n") + 1 if t else 0
        self.stats_label.setText("共 %d 字 · %d 行" % (chars, lines))

    def _update_note(self) -> None:
        spec = self.font_combo.spec()
        if spec.kind == "base14" and fonts.needs_cjk(self.text()):
            self.note.setText("西文字体写不了中文，写入时会自动换成中文字体。")
        else:
            self.note.setText("")

    def values(self) -> dict:
        spec = self.font_combo.spec()
        return dict(
            text=self.text(),
            spec=spec,
            size=self.size_spin.value(),
            color=self.color_btn.color(),
            bold=self.bold_btn.isChecked(),
            italic=self.italic_btn.isChecked(),
            underline=False if self.single_line else self.underline_btn.isChecked(),
            strikeout=False if self.single_line else self.strikeout_btn.isChecked(),
            align="left" if self.single_line else self._align,
            line_height=textbox.LINE_HEIGHT if self.single_line else self.line_height_spin.value(),
            wrap_width=(None if (self.single_line or not self.wrap_cb.isChecked()) else self.wrap_spin.value()),
        )
