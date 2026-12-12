"""批注与便签内容编辑框：支持富文本格式（字体、字号、文字颜色、粗体/斜体/下划线/删除线、
对齐、行距、列表、缩进、自动换行、清除格式），按 PDF 标准 /RC 持久化保存。"""
from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import Qt
from PyQt5.QtGui import (QColor, QFont, QKeySequence, QTextBlockFormat, QTextCharFormat,
                         QTextCursor, QTextListFormat)
from PyQt5.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                             QFontComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QShortcut,
                             QTextEdit, QToolButton, QVBoxLayout)

from app import fonts
from app.dialogs.text_dialog import _style_button, _vdiv
from app.dialogs.widgets import ColorButton


class _RichAnnotEdit(QTextEdit):
    """支持富文本格式的批注编辑框，粘贴纯文本时自动规范化换行符与制表符，不丢字。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptRichText(True)
        self.setTabChangesFocus(False)

    def insertFromMimeData(self, source) -> None:
        if source is not None and source.hasText() and not source.hasHtml():
            clean = fonts.normalize_text(source.text())
            if clean:
                self.insertPlainText(clean)
            return
        super().insertFromMimeData(source)


class AnnotContentDialog(QDialog):
    def __init__(self, parent, title: str = "编辑批注内容", text: str = "", html: str = "",
                 annot_title: str = "", color=(1.0, 0.85, 0.0),
                 fill_color: Optional[tuple] = None, fontsize: float = 12.0,
                 align: str = "left", is_freetext: bool = False,
                 hint: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.is_freetext = is_freetext
        self._syncing = False

        self.setMinimumSize(700, 410)
        self.resize(760, 500)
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

        # 第 1 行：字符格式
        row1 = QHBoxLayout()
        row1.setSpacing(6)
        self.font_combo = QFontComboBox()
        self.font_combo.setMinimumWidth(160)
        self.font_combo.setMaximumWidth(220)
        row1.addWidget(self.font_combo)

        self.size_combo = QComboBox()
        self.size_combo.setEditable(True)
        self.size_combo.setFixedWidth(84)
        for sz in ("9", "10", "11", "12", "14", "16", "18", "20", "24", "28", "36", "48"):
            self.size_combo.addItem(sz)
        self.size_combo.setCurrentText(str(int(round(fontsize))))
        self.size_combo.lineEdit().setCursorPosition(0)
        row1.addWidget(self.size_combo)

        row1.addSpacing(2)
        row1.addWidget(_vdiv())
        row1.addSpacing(2)

        self.bold_btn = _style_button("B", "粗体 (Ctrl+B)", bold=True, shortcut="Ctrl+B", square=True)
        self.italic_btn = _style_button("I", "斜体 (Ctrl+I)", italic=True, shortcut="Ctrl+I", square=True)
        self.underline_btn = _style_button("U", "下划线 (Ctrl+U)", underline=True, shortcut="Ctrl+U", square=True)
        self.strikeout_btn = _style_button("S", "删除线", strikeout=True, square=True)
        for b in (self.bold_btn, self.italic_btn, self.underline_btn, self.strikeout_btn):
            row1.addWidget(b)

        row1.addSpacing(2)
        row1.addWidget(_vdiv())
        row1.addSpacing(2)

        lbl_tc = QLabel("字色")
        lbl_tc.setStyleSheet("color: #6E6E73;")
        row1.addWidget(lbl_tc)
        init_text_color = color if is_freetext else (0.0, 0.0, 0.0)
        self.text_color_btn = ColorButton(init_text_color, title="文字颜色")
        row1.addWidget(self.text_color_btn)

        row1.addStretch(1)
        self.clear_fmt_btn = _style_button("清除格式", "清除所选文字的格式", checkable=False)
        row1.addWidget(self.clear_fmt_btn)
        fmt_lay.addLayout(row1)

        hsep = QFrame()
        hsep.setFixedHeight(1)
        hsep.setStyleSheet("background-color: #F2F2F7; border: none;")
        fmt_lay.addWidget(hsep)

        # 第 2 行：段落格式（对齐、行距、列表、缩进、自动换行）
        row2 = QHBoxLayout()
        row2.setSpacing(6)
        self.align_group = QButtonGroup(self)
        self.align_group.setExclusive(True)
        self.align_btns = {}
        for key, label, qt_al in (("left", "左对齐", Qt.AlignLeft),
                                  ("center", "居中", Qt.AlignHCenter),
                                  ("right", "右对齐", Qt.AlignRight)):
            b = _style_button(label, label)
            self.align_group.addButton(b)
            self.align_btns[key] = b
            b.clicked.connect(lambda _c=False, a=qt_al: self._set_align(a))
            row2.addWidget(b)

        row2.addSpacing(2)
        row2.addWidget(_vdiv())
        row2.addSpacing(2)

        lbl_lh = QLabel("行距")
        lbl_lh.setStyleSheet("color: #6E6E73;")
        row2.addWidget(lbl_lh)
        self.lh_combo = QComboBox()
        self.lh_combo.setFixedWidth(100)
        for label, val in (("1.0", 1.0), ("1.15", 1.15), ("1.3", 1.3), ("1.5", 1.5), ("2.0", 2.0)):
            self.lh_combo.addItem(label + " 倍", val)
        self.lh_combo.setCurrentIndex(2)  # 默认 1.3 倍
        row2.addWidget(self.lh_combo)

        row2.addSpacing(2)
        row2.addWidget(_vdiv())
        row2.addSpacing(2)

        self.bullet_btn = _style_button("• 列表", "无序列表", checkable=False)
        self.number_btn = _style_button("1. 编号", "有序列表", checkable=False)
        self.indent_btn = _style_button("缩进", "增加段落缩进", checkable=False)
        self.outdent_btn = _style_button("反缩进", "减少段落缩进", checkable=False)
        for b in (self.bullet_btn, self.number_btn, self.indent_btn, self.outdent_btn):
            row2.addWidget(b)

        row2.addStretch(1)
        self.wrap_cb = QCheckBox("自动换行")
        self.wrap_cb.setChecked(True)
        row2.addWidget(self.wrap_cb)
        fmt_lay.addLayout(row2)
        lay.addWidget(fmt_bar)

        # ---- 批注属性行：标题、颜色（FreeText 额外提供背景色） ----
        row3 = QHBoxLayout()
        row3.setSpacing(6)
        row3.addWidget(QLabel("标题/作者"))
        self.title_edit = QLineEdit(annot_title)
        self.title_edit.setPlaceholderText("可选")
        row3.addWidget(self.title_edit, 1)

        if is_freetext:
            self.bg_cb = QCheckBox("填充背景")
            self.bg_cb.setChecked(fill_color is not None)
            self.bg_color_btn = ColorButton(fill_color or (1.0, 1.0, 0.85), title="背景颜色")
            self.bg_color_btn.setEnabled(self.bg_cb.isChecked())
            self.bg_cb.toggled.connect(self.bg_color_btn.setEnabled)
            row3.addWidget(self.bg_cb)
            row3.addWidget(self.bg_color_btn)
            self.annot_color_btn = None
        else:
            row3.addWidget(QLabel("批注颜色"))
            self.annot_color_btn = ColorButton(color, title="批注颜色")
            row3.addWidget(self.annot_color_btn)
            self.bg_cb = None
            self.bg_color_btn = None
        lay.addLayout(row3)

        # ---- 富文本编辑区 ----
        self.editor = _RichAnnotEdit()
        self.editor.setMinimumHeight(200)
        self.editor.setPlaceholderText("在此输入批注内容…可选中文字调整字体、字号、颜色、加粗、斜体、对齐、列表和行距。")
        default_font = QFont(self.editor.font())
        default_font.setPointSizeF(max(9.0, min(float(fontsize), 28.0)))
        self.editor.setFont(default_font)
        self.editor.setStyleSheet("QTextEdit { background: #ffffff; padding: 6px; }")
        if html and html.strip():
            self.editor.setHtml(html)
        else:
            self.editor.setPlainText(fonts.normalize_text(text))
            if is_freetext:
                self._apply_initial_freetext_style(fontsize, init_text_color, align)
        lay.addWidget(self.editor, 1)

        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.accept)
        QShortcut(QKeySequence("Ctrl+Enter"), self, activated=self.accept)

        # ---- 底部状态与按钮 ----
        foot = QHBoxLayout()
        self.stats_label = QLabel()
        self.stats_label.setStyleSheet("color: #666;")
        foot.addWidget(self.stats_label)
        foot.addStretch(1)
        hint_lbl = QLabel("可选中局部文字调格式 · Ctrl+Enter 确定")
        hint_lbl.setStyleSheet("color: #888;")
        foot.addWidget(hint_lbl)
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
        self.font_combo.currentFontChanged.connect(self._on_font_family)
        self.size_combo.currentTextChanged.connect(self._on_font_size)
        self.bold_btn.clicked.connect(self._on_bold)
        self.italic_btn.clicked.connect(self._on_italic)
        self.underline_btn.clicked.connect(self._on_underline)
        self.strikeout_btn.clicked.connect(self._on_strikeout)
        self.text_color_btn.colorChanged.connect(self._on_text_color)
        self.clear_fmt_btn.clicked.connect(self._clear_format)
        self.lh_combo.currentIndexChanged.connect(self._on_line_height)
        self.bullet_btn.clicked.connect(lambda: self._toggle_list(QTextListFormat.ListDisc))
        self.number_btn.clicked.connect(lambda: self._toggle_list(QTextListFormat.ListDecimal))
        self.indent_btn.clicked.connect(lambda: self._adjust_indent(1))
        self.outdent_btn.clicked.connect(lambda: self._adjust_indent(-1))
        self.wrap_cb.toggled.connect(self._on_wrap_toggled)
        self.editor.currentCharFormatChanged.connect(self._sync_toolbar)
        self.editor.cursorPositionChanged.connect(self._sync_toolbar)
        self.editor.textChanged.connect(self._update_stats)

        self._sync_toolbar()
        self._update_stats()
        self.editor.setFocus()

    def _apply_initial_freetext_style(self, fontsize: float, rgb: tuple, align: str) -> None:
        c = QTextCursor(self.editor.document())
        c.select(QTextCursor.Document)
        cf = QTextCharFormat()
        cf.setFontPointSize(max(8.0, min(float(fontsize), 48.0)))
        cf.setForeground(QColor(int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255)))
        c.mergeCharFormat(cf)
        align_map = {"left": Qt.AlignLeft, "center": Qt.AlignHCenter, "right": Qt.AlignRight}
        bf = QTextBlockFormat()
        bf.setAlignment(align_map.get(align, Qt.AlignLeft))
        c.mergeBlockFormat(bf)

    def _merge_char_format(self, fmt: QTextCharFormat) -> None:
        cur = self.editor.textCursor()
        if not cur.hasSelection():
            self.editor.mergeCurrentCharFormat(fmt)
        else:
            cur.mergeCharFormat(fmt)
            self.editor.mergeCurrentCharFormat(fmt)
        self.editor.setFocus()

    def _on_font_family(self, qfont: QFont) -> None:
        if self._syncing:
            return
        fmt = QTextCharFormat()
        fmt.setFontFamily(qfont.family())
        self._merge_char_format(fmt)

    def _on_font_size(self, text: str) -> None:
        if self._syncing:
            return
        try:
            sz = float(text.strip())
        except ValueError:
            return
        if not (6.0 <= sz <= 144.0):
            return
        fmt = QTextCharFormat()
        fmt.setFontPointSize(sz)
        self._merge_char_format(fmt)

    def _on_bold(self, checked: bool) -> None:
        if self._syncing:
            return
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Bold if checked else QFont.Normal)
        self._merge_char_format(fmt)

    def _on_italic(self, checked: bool) -> None:
        if self._syncing:
            return
        fmt = QTextCharFormat()
        fmt.setFontItalic(checked)
        self._merge_char_format(fmt)

    def _on_underline(self, checked: bool) -> None:
        if self._syncing:
            return
        fmt = QTextCharFormat()
        fmt.setFontUnderline(checked)
        self._merge_char_format(fmt)

    def _on_strikeout(self, checked: bool) -> None:
        if self._syncing:
            return
        fmt = QTextCharFormat()
        fmt.setFontStrikeOut(checked)
        self._merge_char_format(fmt)

    def _on_text_color(self, rgb: tuple) -> None:
        if self._syncing:
            return
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255)))
        self._merge_char_format(fmt)

    def _set_align(self, qt_align) -> None:
        if self._syncing:
            return
        self.editor.setAlignment(qt_align)
        self.editor.setFocus()

    def _on_line_height(self, _index: int) -> None:
        if self._syncing:
            return
        val = self.lh_combo.currentData()
        if not val:
            return
        cur = self.editor.textCursor()
        bf = QTextBlockFormat()
        bf.setLineHeight(float(val) * 100.0, QTextBlockFormat.ProportionalHeight)
        cur.mergeBlockFormat(bf)
        self.editor.setFocus()

    def _toggle_list(self, style) -> None:
        cur = self.editor.textCursor()
        lst = cur.currentList()
        if lst is not None and lst.format().style() == style:
            # 取消当前段落的列表格式
            cur.beginEditBlock()
            bf = cur.blockFormat()
            bf.setObjectIndex(-1)
            cur.setBlockFormat(bf)
            cur.endEditBlock()
        else:
            lf = QTextListFormat()
            lf.setStyle(style)
            cur.createList(lf)
        self.editor.setFocus()

    def _adjust_indent(self, delta: int) -> None:
        cur = self.editor.textCursor()
        bf = cur.blockFormat()
        bf.setIndent(max(0, bf.indent() + delta))
        cur.setBlockFormat(bf)
        self.editor.setFocus()

    def _clear_format(self) -> None:
        cur = self.editor.textCursor()
        cur.beginEditBlock()
        if not cur.hasSelection():
            cur.select(QTextCursor.BlockUnderCursor)
        plain_cf = QTextCharFormat()
        plain_cf.setFontPointSize(12.0)
        cur.setCharFormat(plain_cf)
        bf = QTextBlockFormat()
        bf.setAlignment(Qt.AlignLeft)
        bf.setIndent(0)
        cur.setBlockFormat(bf)
        cur.endEditBlock()
        self.editor.setCurrentCharFormat(plain_cf)
        self._sync_toolbar()
        self.editor.setFocus()

    def _on_wrap_toggled(self, checked: bool) -> None:
        self.editor.setLineWrapMode(QTextEdit.WidgetWidth if checked else QTextEdit.NoWrap)

    def _sync_toolbar(self, *_args) -> None:
        self._syncing = True
        try:
            cf = self.editor.currentCharFormat()
            f = cf.font()
            self.font_combo.setCurrentFont(f)
            sz = cf.fontPointSize() or f.pointSizeF() or 12.0
            if sz > 0:
                self.size_combo.setCurrentText(str(int(round(sz))))
                self.size_combo.lineEdit().setCursorPosition(0)
            self.bold_btn.setChecked(cf.fontWeight() >= QFont.Bold)
            self.italic_btn.setChecked(cf.fontItalic())
            self.underline_btn.setChecked(cf.fontUnderline())
            self.strikeout_btn.setChecked(cf.fontStrikeOut())
            fg = cf.foreground().color()
            if fg.isValid() and cf.hasProperty(QTextCharFormat.ForegroundBrush):
                self.text_color_btn.set_color((fg.redF(), fg.greenF(), fg.blueF()))

            al = self.editor.alignment()
            if al & Qt.AlignHCenter:
                self.align_btns["center"].setChecked(True)
            elif al & Qt.AlignRight:
                self.align_btns["right"].setChecked(True)
            else:
                self.align_btns["left"].setChecked(True)
        finally:
            self._syncing = False

    def _update_stats(self) -> None:
        t = fonts.normalize_text(self.editor.toPlainText())
        chars = len(t.replace("\n", ""))
        lines = t.count("\n") + 1 if t else 0
        self.stats_label.setText("共 %d 字 · %d 行" % (chars, lines))

    def _current_align_key(self) -> str:
        al = self.editor.alignment()
        if al & Qt.AlignHCenter:
            return "center"
        if al & Qt.AlignRight:
            return "right"
        return "left"

    def _current_fontsize(self) -> float:
        try:
            v = float(self.size_combo.currentText().strip())
            if 6.0 <= v <= 144.0:
                return v
        except ValueError:
            pass
        return 12.0

    def values(self) -> dict:
        text = fonts.normalize_text(self.editor.toPlainText())
        html = self.editor.toHtml() if text.strip() else ""
        if self.is_freetext:
            color = self.text_color_btn.color()
            fill_color = self.bg_color_btn.color() if (self.bg_cb and self.bg_cb.isChecked()) else None
        else:
            color = self.annot_color_btn.color() if self.annot_color_btn else (1.0, 0.85, 0.0)
            fill_color = None
        return dict(
            text=text,
            html=html,
            title=self.title_edit.text().strip(),
            color=color,
            fill_color=fill_color,
            fontsize=self._current_fontsize(),
            align=self._current_align_key(),
        )
