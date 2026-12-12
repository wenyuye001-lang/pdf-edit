"""合并、拆分、水印、密码、签名等对话框。"""
from __future__ import annotations

import os
from typing import List, Optional

from PyQt5.QtCore import QBuffer, QByteArray, QIODevice, QPointF, Qt
from PyQt5.QtGui import QImage, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                             QFileDialog, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                             QListWidget, QMessageBox, QPushButton, QRadioButton, QSlider, QSpinBox,
                             QVBoxLayout, QWidget)

from app.dialogs.widgets import ColorButton, FontCombo
from app.ops.security import Security


def _buttons(dlg: QDialog, ok_text: str = "确定") -> QDialogButtonBox:
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    ok_btn = box.button(QDialogButtonBox.Ok)
    ok_btn.setText(ok_text)
    ok_btn.setProperty("primary", True)
    ok_btn.setDefault(True)
    box.button(QDialogButtonBox.Cancel).setText("取消")
    box.accepted.connect(dlg.accept)
    box.rejected.connect(dlg.reject)
    return box


class MergeDialog(QDialog):
    """选择多个 PDF，调整顺序后合并。"""

    def __init__(self, parent, start_dir: str = "", initial: Optional[List[str]] = None):
        super().__init__(parent)
        self.setWindowTitle("合并 PDF")
        self.resize(560, 400)
        self.start_dir = start_dir
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("按列表顺序合并成一个文件，可以拖动调整顺序："))
        row = QHBoxLayout()
        self.list = QListWidget()
        self.list.setDragDropMode(QListWidget.InternalMove)
        row.addWidget(self.list, 1)
        col = QVBoxLayout()
        for text, slot in (("添加文件…", self._add), ("移除", self._remove),
                           ("上移", lambda: self._move(-1)), ("下移", lambda: self._move(1))):
            b = QPushButton(text)
            b.clicked.connect(slot)
            col.addWidget(b)
        col.addStretch(1)
        row.addLayout(col)
        lay.addLayout(row)
        lay.addWidget(_buttons(self, "合并"))
        for p in initial or []:
            self.list.addItem(p)

    def _add(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "选择 PDF 文件", self.start_dir, "PDF 文件 (*.pdf *.PDF)")
        for f in files:
            self.list.addItem(f)
        if files:
            self.start_dir = os.path.dirname(files[0])

    def _remove(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))

    def _move(self, delta: int) -> None:
        row = self.list.currentRow()
        new = row + delta
        if row < 0 or not (0 <= new < self.list.count()):
            return
        item = self.list.takeItem(row)
        self.list.insertItem(new, item)
        self.list.setCurrentRow(new)

    def paths(self) -> List[str]:
        return [self.list.item(i).text() for i in range(self.list.count())]

    def accept(self) -> None:
        if self.list.count() < 2:
            QMessageBox.information(self, "合并 PDF", "请至少添加两个文件。")
            return
        super().accept()


class SplitDialog(QDialog):
    def __init__(self, parent, page_count: int, out_dir: str):
        super().__init__(parent)
        self.setWindowTitle("拆分 PDF")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("当前文档共 %d 页。" % page_count))
        self.r_single = QRadioButton("每页一个文件")
        self.r_every = QRadioButton("每")
        self.every = QSpinBox()
        self.every.setRange(1, max(1, page_count))
        self.every.setValue(min(10, max(1, page_count)))
        self.r_ranges = QRadioButton("按页码范围，每份之间用分号隔开：")
        self.ranges = QLineEdit()
        self.ranges.setPlaceholderText("例如：1-3; 4-10; 11-")
        self.r_every.setChecked(True)
        group = QButtonGroup(self)
        for r in (self.r_single, self.r_every, self.r_ranges):
            group.addButton(r)
        lay.addWidget(self.r_single)
        row = QHBoxLayout()
        row.addWidget(self.r_every)
        row.addWidget(self.every)
        row.addWidget(QLabel("页一个文件"))
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(self.r_ranges)
        lay.addWidget(self.ranges)
        self.ranges.textEdited.connect(lambda _t: self.r_ranges.setChecked(True))
        row = QHBoxLayout()
        row.addWidget(QLabel("保存到："))
        self.dir_edit = QLineEdit(out_dir)
        row.addWidget(self.dir_edit, 1)
        b = QPushButton("浏览…")
        b.clicked.connect(self._browse)
        row.addWidget(b)
        lay.addLayout(row)
        lay.addWidget(_buttons(self, "拆分"))

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择保存文件夹", self.dir_edit.text())
        if d:
            self.dir_edit.setText(d)

    def values(self):
        if self.r_single.isChecked():
            return "single", "", self.dir_edit.text()
        if self.r_every.isChecked():
            return "every", str(self.every.value()), self.dir_edit.text()
        return "ranges", self.ranges.text(), self.dir_edit.text()


class WatermarkDialog(QDialog):
    def __init__(self, parent, current_page: int):
        super().__init__(parent)
        self.setWindowTitle("添加文字水印")
        form = QFormLayout(self)
        self.text = QLineEdit("内部资料")
        form.addRow("水印文字", self.text)
        self.font = FontCombo()
        form.addRow("字体", self.font)
        self.size = QDoubleSpinBox()
        self.size.setRange(6, 300)
        self.size.setValue(48)
        form.addRow("字号", self.size)
        self.color = ColorButton((0.6, 0.6, 0.6))
        form.addRow("颜色", self.color)
        row = QHBoxLayout()
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(5, 100)
        self.opacity.setValue(30)
        self.opacity_label = QLabel("30%")
        self.opacity.valueChanged.connect(lambda v: self.opacity_label.setText("%d%%" % v))
        row.addWidget(self.opacity, 1)
        row.addWidget(self.opacity_label)
        form.addRow("不透明度", row)
        self.angle = QSpinBox()
        self.angle.setRange(-180, 180)
        self.angle.setValue(45)
        self.angle.setSuffix("°")
        form.addRow("角度（逆时针）", self.angle)
        self.tiled = QCheckBox("铺满整页（否则只在页面中央放一个）")
        form.addRow("", self.tiled)
        self.pages = QLineEdit()
        self.pages.setPlaceholderText("留空表示全部页面，例如 1-3,5")
        form.addRow("页码范围", self.pages)
        form.addRow(_buttons(self, "添加"))

    def values(self) -> dict:
        return dict(text=self.text.text(), spec=self.font.spec(), fontsize=self.size.value(),
                    color=self.color.color(), opacity=self.opacity.value() / 100.0,
                    angle=self.angle.value(), tiled=self.tiled.isChecked(), pages=self.pages.text())


class SecurityDialog(QDialog):
    def __init__(self, parent, current: Optional[Security]):
        super().__init__(parent)
        self.setWindowTitle("设置密码")
        form = QFormLayout(self)
        tip = QLabel("保存时用 AES-256 加密。打开密码：打开文件时要输入；"
                     "权限密码：用来限制打印、复制、修改（不填则和打开密码相同）。")
        tip.setWordWrap(True)
        form.addRow(tip)
        self.user = QLineEdit(current.user_pw if current else "")
        self.user.setEchoMode(QLineEdit.Password)
        self.user2 = QLineEdit(current.user_pw if current else "")
        self.user2.setEchoMode(QLineEdit.Password)
        self.owner = QLineEdit(current.owner_pw if current and current.owner_pw != current.user_pw else "")
        self.owner.setEchoMode(QLineEdit.Password)
        form.addRow("打开密码", self.user)
        form.addRow("再输一次", self.user2)
        form.addRow("权限密码", self.owner)
        self.p_print = QCheckBox("允许打印")
        self.p_copy = QCheckBox("允许复制内容")
        self.p_modify = QCheckBox("允许修改")
        self.p_annot = QCheckBox("允许批注、填表")
        for cb, val in ((self.p_print, current.allow_print if current else True),
                        (self.p_copy, current.allow_copy if current else True),
                        (self.p_modify, current.allow_modify if current else True),
                        (self.p_annot, current.allow_annotate if current else True)):
            cb.setChecked(val)
            form.addRow("", cb)
        form.addRow(_buttons(self))

    def accept(self) -> None:
        if not self.user.text() and not self.owner.text():
            QMessageBox.warning(self, "设置密码", "请至少填写打开密码或权限密码。")
            return
        if self.user.text() != self.user2.text():
            QMessageBox.warning(self, "设置密码", "两次输入的打开密码不一致。")
            return
        super().accept()

    def security(self) -> Security:
        return Security(user_pw=self.user.text(), owner_pw=self.owner.text(),
                        allow_print=self.p_print.isChecked(), allow_copy=self.p_copy.isChecked(),
                        allow_modify=self.p_modify.isChecked(), allow_annotate=self.p_annot.isChecked())


class _SignaturePad(QWidget):
    """手写签名板。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(520, 200)
        self.setAttribute(Qt.WA_StaticContents)
        self.paths: List[QPainterPath] = []
        self.pen_width = 3.0
        self.setCursor(Qt.CrossCursor)

    def clear(self) -> None:
        self.paths = []
        self.update()

    def mousePressEvent(self, e) -> None:
        path = QPainterPath(QPointF(e.pos()))
        self.paths.append(path)
        self.update()

    def mouseMoveEvent(self, e) -> None:
        if self.paths and e.buttons() & Qt.LeftButton:
            self.paths[-1].lineTo(QPointF(e.pos()))
            self.update()

    def _draw(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(Qt.black, self.pen_width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        for p in self.paths:
            painter.drawPath(p)

    def paintEvent(self, e) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.white)
        painter.setPen(QPen(Qt.lightGray, 1, Qt.DashLine))
        y = int(self.height() * 0.75)
        painter.drawLine(20, y, self.width() - 20, y)
        self._draw(painter)

    def to_png(self) -> Optional[bytes]:
        """导出成透明背景的 PNG，裁掉四周空白，按 3 倍分辨率输出，放大也清晰。"""
        if not self.paths:
            return None
        bounds = self.paths[0].boundingRect()
        for p in self.paths[1:]:
            bounds = bounds.united(p.boundingRect())
        m = self.pen_width * 2
        bounds = bounds.adjusted(-m, -m, m, m)
        scale = 3
        img = QImage(int(bounds.width() * scale) + 1, int(bounds.height() * scale) + 1, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        painter = QPainter(img)
        painter.scale(scale, scale)
        painter.translate(-bounds.topLeft())
        self._draw(painter)
        painter.end()
        data = QByteArray()
        buf = QBuffer(data)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        return bytes(data)


class SignatureDialog(QDialog):
    """选择签名：手写，或者从图片文件导入（印章、签名扫描件，PNG 透明背景效果最好）。"""

    def __init__(self, parent, start_dir: str = ""):
        super().__init__(parent)
        self.setWindowTitle("选择签名或图片")
        self.start_dir = start_dir
        self.image: Optional[bytes] = None
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("在下面的白色区域里用鼠标写签名："))
        self.pad = _SignaturePad()
        lay.addWidget(self.pad)
        row = QHBoxLayout()
        clear = QPushButton("清除重写")
        clear.clicked.connect(self.pad.clear)
        row.addWidget(clear)
        row.addWidget(QLabel("笔画粗细"))
        width = QSpinBox()
        width.setRange(1, 10)
        width.setValue(3)
        width.valueChanged.connect(self._set_width)
        row.addWidget(width)
        row.addStretch(1)
        load = QPushButton("改用图片文件…")
        load.clicked.connect(self._load)
        row.addWidget(load)
        lay.addLayout(row)
        lay.addWidget(_buttons(self, "使用手写签名"))

    def _set_width(self, v: int) -> None:
        self.pad.pen_width = float(v)
        self.pad.update()

    def _load(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择签名或印章图片", self.start_dir,
                                              "图片 (*.png *.jpg *.jpeg *.bmp)")
        if not path:
            return
        with open(path, "rb") as f:
            self.image = f.read()
        super().accept()

    def accept(self) -> None:
        png = self.pad.to_png()
        if png is None:
            QMessageBox.information(self, "签名", "请先在白色区域里写签名，或者选择图片文件。")
            return
        self.image = png
        super().accept()


class PasswordDialog(QDialog):
    def __init__(self, parent, filename: str, retry: bool):
        super().__init__(parent)
        self.setWindowTitle("需要密码")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(("密码不正确，请重新输入。\n" if retry else "") + "「%s」已加密，请输入密码：" % filename))
        self.edit = QLineEdit()
        self.edit.setEchoMode(QLineEdit.Password)
        lay.addWidget(self.edit)
        lay.addWidget(_buttons(self, "打开"))

    def password(self) -> str:
        return self.edit.text()
