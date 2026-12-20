"""Review a scan replacement on a disposable page before modifying the PDF."""
from __future__ import annotations

import fitz
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QVBoxLayout

from app import fonts
from app.dialogs.text_dialog import TextDialog
from app.dialogs.widgets import ColorButton
from app.ops import image_text, textbox


def _preview(parent, page, rect, bg, values):
    dlg = QDialog(parent)
    dlg.setWindowTitle("预览图片文字修改")
    layout = QVBoxLayout(dlg)
    r = rect * page.rotation_matrix
    w, h = textbox.text_box_size(values["text"], values["spec"], values["bold"],
                                 values["italic"], values["size"])
    clip = (r | fitz.Rect(r.x0, r.y0, r.x0+w, r.y0+h)) + (-24, -24, 24, 24)
    clip &= page.rect
    scale = min(4, 740/clip.width, 200/clip.height)
    with fitz.open() as temp:
        temp.insert_pdf(page.parent, from_page=page.number, to_page=page.number)
        copy = temp[0]
        for title in ("原图", "修改后"):
            if title == "修改后":
                image_text.replace(copy, rect, bg, values)
            pix = copy.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip)
            label = QLabel()
            label.setPixmap(QPixmap.fromImage(QImage(pix.samples, pix.width, pix.height,
                                                      pix.stride, QImage.Format_RGB888).copy()))
            layout.addWidget(QLabel(title))
            layout.addWidget(label, alignment=Qt.AlignCenter)
    if w > r.width + 1:
        layout.addWidget(QLabel("新文字比原区域宽，请检查是否遮挡相邻内容或超出页面。"))
    layout.addWidget(QLabel("原图仍可能被提取，不能用于保密脱敏。请检查底纹、表格线和印章。"))
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText("应用修改" if values["text"].strip() else "确认清除")
    buttons.button(QDialogButtonBox.Cancel).setText("返回调整")
    buttons.accepted.connect(dlg.accept)
    buttons.rejected.connect(dlg.reject)
    layout.addWidget(buttons)
    return dlg.exec_() == QDialog.Accepted


def edit_scan(parent, page, rect, text, confidence):
    bg, ink = image_text.sample(page, rect)
    spec = fonts.match_font("", 0, text)[0] if text else fonts.default_cjk()
    size = image_text.guess_size(rect * page.rotation_matrix, text, spec)
    hint = "请核对识别结果。清空文字将仅覆盖原区域。"
    if confidence < 70:
        hint = "识别结果不确定，请对照原图输入。" + hint
    dlg = TextDialog(parent, "修改图片文字", text=text, font_key=spec.key, size=size,
                     color=ink, single_line=True, hint=hint)
    row = QHBoxLayout()
    row.addWidget(QLabel("覆盖区域的背景色"))
    color = ColorButton(bg, title="选择背景色")
    row.addWidget(color)
    fit = QCheckBox("过长时缩小字号以适应选区")
    fit.setChecked(True)
    row.addWidget(fit)
    row.addStretch()
    dlg.layout().insertLayout(1, row)
    while dlg.exec_() == QDialog.Accepted:
        values = dlg.values()
        if fit.isChecked() and values["text"].strip():
            width = fonts.measure_text_width(values["text"], values["spec"],
                                             values["bold"], values["italic"], size=1)
            if width:
                limit = (rect * page.rotation_matrix).width / width
                values["size"] = max(4, min(values["size"], int(limit * 10) / 10))
        if _preview(parent, page, rect, color.color(), values):
            return color.color(), values
    return None
