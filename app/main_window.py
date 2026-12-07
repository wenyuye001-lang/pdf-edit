"""主窗口：菜单、工具栏、缩略图、页面视图、状态栏，以及各项功能的入口。"""
from __future__ import annotations

import os
import sys
from typing import Dict, List, Optional

import fitz
from PyQt5.QtCore import QT_VERSION_STR, QSettings, QStandardPaths, Qt, QUrl
from PyQt5.QtGui import QDesktopServices, QIcon, QKeySequence
from PyQt5.QtWidgets import (QAction, QActionGroup, QApplication, QComboBox, QDockWidget,
                             QDoubleSpinBox, QFileDialog, QInputDialog, QLabel, QLineEdit,
                             QMainWindow, QMessageBox, QPushButton, QSpinBox, QStackedWidget,
                             QStyle, QToolBar, QToolButton, QVBoxLayout, QWidget)

from app import fonts
from app.dialogs.dialogs import (MergeDialog, PasswordDialog, SecurityDialog, SignatureDialog,
                                 SplitDialog, WatermarkDialog)
from app.dialogs.widgets import ColorButton
from app.document import PasswordRequired, PdfDocument
from app.ops import pages as page_ops
from app.ops import search as search_ops
from app.ops import watermark as watermark_ops
from app.page_view import PageView
from app.thumbnails import ThumbnailList
from app.tools.base import ToolSettings
from app.tools.draw_tool import DrawTool
from app.tools.markup_tool import MarkupTool
from app.tools.note_tool import NoteTool
from app.tools.select_tool import HandTool, SelectTool
from app.tools.stamp_tool import StampTool
from app.tools.text_tools import AddTextTool, EditTextTool

APP_NAME = "PDF 编辑器"
MAX_RECENT = 10

HELP_TEXT = """<h3>使用说明</h3>
<p><b>打开文件</b>：菜单“文件 → 打开”，或者把 PDF 拖进窗口。</p>
<p><b>浏览</b>：滚轮翻页，Ctrl+滚轮缩放，按住鼠标中键拖动页面。左侧缩略图点击跳转。</p>
<p><b>页面管理</b>：在左侧缩略图里选中页面（按住 Ctrl 或 Shift 多选），右键可以旋转、删除、导出；
直接拖动缩略图可以调整页面顺序。合并、拆分在“文件”菜单里。</p>
<p><b>批注</b>：选择工具栏上的高亮、下划线、删除线后拖过文字；画笔、矩形、椭圆、箭头直接在页面上拖动；
便签点一下即可。用“选择”工具点中批注后，可以拖动、按 Delete 删除，右键改颜色。</p>
<p><b>添加文字</b>：选“添加文字”，在页面上点一下，输入文字、选好字体和字号。写好的文字是一个文字框：
用“添加文字”或“选择”工具点中它，拖动可以移动，拖四个角可以放大缩小，方向键微调位置，
双击修改内容，按 Delete 删除。</p>
<p><b>修改文字</b>：选“修改文字”，鼠标移到文字上会出现蓝框，点击后修改。每次修改一段同样式的文字，
不会重新排版整段。扫描版 PDF 没有文字层，不能直接修改。</p>
<p><b>签名</b>：选“签名”工具，第一次使用会让你手写签名或选择图片（PNG 透明背景效果最好），
然后在页面上单击或拖出一个框放置。</p>
<p><b>水印、密码</b>：在“安全”菜单里。设置的密码在下次保存时生效。</p>
<p>所有修改都可以按 Ctrl+Z 撤销，按 Ctrl+S 保存。</p>"""


def _icon(theme: str, fallback: Optional[QStyle.StandardPixmap] = None) -> QIcon:
    icon = QIcon.fromTheme(theme)
    if icon.isNull() and fallback is not None:
        icon = QApplication.style().standardIcon(fallback)
    return icon


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.store = QSettings()
        self.document = PdfDocument(self)
        self.settings = ToolSettings()
        self._load_settings()

        self.view = PageView(self.document)
        self.thumbs = ThumbnailList(self.document)
        self.thumbs.context_actions = self._thumb_actions

        self.stack = QStackedWidget()
        self.stack.addWidget(self._welcome_widget())
        self.stack.addWidget(self.view)
        self.setCentralWidget(self.stack)

        self.dock = QDockWidget("页面", self)
        self.dock.setObjectName("thumbs")
        self.dock.setWidget(self.thumbs)
        self.dock.setFeatures(QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.dock)

        self.tools: Dict[str, object] = {
            "select": SelectTool(self),
            "hand": HandTool(self),
            "highlight": MarkupTool(self, "highlight"),
            "underline": MarkupTool(self, "underline"),
            "strikeout": MarkupTool(self, "strikeout"),
            "ink": DrawTool(self, "ink"),
            "rect": DrawTool(self, "rect"),
            "ellipse": DrawTool(self, "ellipse"),
            "arrow": DrawTool(self, "arrow"),
            "line": DrawTool(self, "line"),
            "note": NoteTool(self),
            "add_text": AddTextTool(self),
            "edit_text": EditTextTool(self),
            "stamp": StampTool(self),
        }

        self._search_hits: List = []
        self._search_index = -1
        self._search_text = ""

        self._create_actions()
        self._create_menus()
        self._create_toolbars()
        self.page_label = QLabel()
        self.zoom_label = QLabel()
        self.statusBar().addPermanentWidget(self.page_label)
        self.statusBar().addPermanentWidget(self.zoom_label)

        self.document.stateChanged.connect(self._update_state)
        self.document.changed.connect(self._on_doc_changed)
        self.view.currentPageChanged.connect(self._on_page_changed)
        self.view.zoomChanged.connect(self._on_zoom_changed)
        self.thumbs.pageClicked.connect(self.view.go_to_page)
        self.thumbs.movePagesRequested.connect(self.move_pages)

        self.setAcceptDrops(True)
        self.resize(1280, 860)
        geo = self.store.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        self.set_tool("select")
        self._update_state()

    # ======================= 界面搭建 =======================

    def _welcome_widget(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addStretch(1)
        title = QLabel("PDF 编辑器")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 28px; color: #555;")
        lay.addWidget(title)
        tip = QLabel("把 PDF 文件拖到这里，或者点击下面的按钮打开")
        tip.setAlignment(Qt.AlignCenter)
        tip.setStyleSheet("color: #777;")
        lay.addWidget(tip)
        btn = QPushButton("打开 PDF 文件…")
        btn.setFixedWidth(200)
        btn.clicked.connect(self.open_dialog)
        lay.addWidget(btn, 0, Qt.AlignCenter)
        self.recent_box = QVBoxLayout()
        lay.addLayout(self.recent_box)
        lay.addStretch(2)
        return w

    def _act(self, text, slot, shortcut=None, icon: Optional[QIcon] = None, needs_doc=True,
             checkable=False, tip=None) -> QAction:
        act = QAction(text, self)
        if icon is not None:
            act.setIcon(icon)
        if shortcut:
            if isinstance(shortcut, (list, tuple)):
                act.setShortcuts([QKeySequence(s) for s in shortcut])
            else:
                act.setShortcut(QKeySequence(shortcut))
        act.setCheckable(checkable)
        if tip:
            act.setToolTip(tip)
            act.setStatusTip(tip)
        act.triggered.connect(lambda _checked=False: slot())
        if needs_doc:
            self._doc_actions.append(act)
        return act

    def _create_actions(self) -> None:
        self._doc_actions: List[QAction] = []
        a = self._act
        self.act_open = a("打开…", self.open_dialog, QKeySequence.Open,
                          _icon("document-open", QStyle.SP_DialogOpenButton), needs_doc=False)
        self.act_save = a("保存", self.save, QKeySequence.Save, _icon("document-save", QStyle.SP_DialogSaveButton))
        self.act_save_as = a("另存为…", self.save_as, "Ctrl+Shift+S", _icon("document-save-as"))
        self.act_merge = a("合并 PDF…", self.merge, needs_doc=False)
        self.act_split = a("拆分当前文档…", self.split)
        self.act_export = a("导出页面…", self.export_pages)
        self.act_close = a("关闭", self.close_document, "Ctrl+W")
        self.act_quit = a("退出", self.close, "Ctrl+Q", needs_doc=False)

        self.act_undo = a("撤销", self.document.undo, QKeySequence.Undo, _icon("edit-undo"))
        self.act_redo = a("重做", self.document.redo, ["Ctrl+Y", "Ctrl+Shift+Z"], _icon("edit-redo"))
        self.act_copy = a("复制所选文字", self.copy_text, QKeySequence.Copy)
        self.act_find = a("查找", self.focus_search, QKeySequence.Find)

        self.act_zoom_in = a("放大", self.view.zoom_in, ["Ctrl+=", "Ctrl++"], _icon("zoom-in"))
        self.act_zoom_out = a("缩小", self.view.zoom_out, "Ctrl+-", _icon("zoom-out"))
        self.act_fit_width = a("适合宽度", lambda: self.view.fit("width"), "Ctrl+1", _icon("zoom-fit-width"))
        self.act_fit_page = a("适合页面", lambda: self.view.fit("page"), "Ctrl+2", _icon("zoom-fit-best"))
        self.act_actual = a("实际大小", lambda: self.view.set_zoom(1.0), "Ctrl+0", _icon("zoom-original"))
        self.act_goto = a("跳转到页…", self.goto_dialog, "Ctrl+G")
        self.act_thumbs = self.dock.toggleViewAction()
        self.act_thumbs.setText("显示页面缩略图")
        self.act_thumbs.setShortcut(QKeySequence("F4"))

        self.act_rot_left = a("向左旋转", lambda: self.rotate(-90), "Ctrl+Shift+L", _icon("object-rotate-left"))
        self.act_rot_right = a("向右旋转", lambda: self.rotate(90), "Ctrl+Shift+R", _icon("object-rotate-right"))
        self.act_del_pages = a("删除页面", self.delete_pages, icon=_icon("edit-delete"))
        self.act_ins_blank = a("插入空白页", self.insert_blank)
        self.act_ins_image = a("插入图片页…", self.insert_image_page)
        self.act_ins_pdf = a("插入其他 PDF…", self.insert_pdf)
        self.act_extract = a("导出所选页面…", self.export_pages)

        self.act_choose_sig = a("选择签名…", self.choose_signature, needs_doc=False)
        self.act_watermark = a("添加文字水印…", self.add_watermark)
        self.act_password = a("设置密码…", self.set_password)
        self.act_unpassword = a("取消密码", self.remove_password)

        self.act_help = a("使用说明", self.show_help, "F1", needs_doc=False)
        self.act_about = a("关于", self.show_about, needs_doc=False)

        # 工具（互斥）
        self.tool_group = QActionGroup(self)
        self.tool_actions: Dict[str, QAction] = {}
        specs = [
            ("select", "选择", "V", "选择文字、选中并移动批注"),
            ("hand", "手型", "H", "拖动页面"),
            ("highlight", "高亮", None, "拖过文字添加高亮"),
            ("underline", "下划线", None, "拖过文字添加下划线"),
            ("strikeout", "删除线", None, "拖过文字添加删除线"),
            ("ink", "画笔", "P", "手写画线"),
            ("rect", "矩形", None, "画矩形框"),
            ("ellipse", "椭圆", None, "画椭圆"),
            ("arrow", "箭头", None, "画箭头"),
            ("line", "直线", None, "画直线"),
            ("note", "便签", "N", "点击添加便签"),
            ("add_text", "添加文字", "T", "在页面上写新文字"),
            ("edit_text", "修改文字", "E", "修改页面上原有的文字"),
            ("stamp", "签名", "S", "放置手写签名或图片印章"),
        ]
        for key, text, sc, tip in specs:
            act = a(text, lambda k=key: self.set_tool(k), sc, checkable=True, tip=tip)
            act.setShortcutContext(Qt.WidgetWithChildrenShortcut)
            self.view.addAction(act)
            self.tool_group.addAction(act)
            self.tool_actions[key] = act
        # 缩略图里按 Delete 删除所选页面
        del_act = QAction(self.thumbs)
        del_act.setShortcut(QKeySequence.Delete)
        del_act.setShortcutContext(Qt.WidgetShortcut)
        del_act.triggered.connect(self.delete_pages)
        self.thumbs.addAction(del_act)

    def _create_menus(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu("文件(&F)")
        m.addAction(self.act_open)
        self.recent_menu = m.addMenu("最近打开")
        m.addSeparator()
        m.addActions([self.act_save, self.act_save_as])
        m.addSeparator()
        m.addActions([self.act_merge, self.act_split, self.act_export])
        m.addSeparator()
        m.addActions([self.act_close, self.act_quit])

        m = mb.addMenu("编辑(&E)")
        m.addActions([self.act_undo, self.act_redo])
        m.addSeparator()
        m.addActions([self.act_copy, self.act_find])

        m = mb.addMenu("视图(&V)")
        m.addActions([self.act_zoom_in, self.act_zoom_out, self.act_actual, self.act_fit_width,
                      self.act_fit_page])
        m.addSeparator()
        m.addActions([self.act_goto, self.act_thumbs])

        m = mb.addMenu("页面(&P)")
        m.addActions([self.act_rot_left, self.act_rot_right, self.act_del_pages])
        m.addSeparator()
        m.addActions([self.act_ins_blank, self.act_ins_image, self.act_ins_pdf])
        m.addSeparator()
        m.addAction(self.act_extract)

        m = mb.addMenu("批注(&A)")
        for k in ("select", "hand", None, "highlight", "underline", "strikeout", None,
                  "ink", "rect", "ellipse", "arrow", "line", "note"):
            if k is None:
                m.addSeparator()
            else:
                m.addAction(self.tool_actions[k])

        m = mb.addMenu("文字(&T)")
        m.addActions([self.tool_actions["add_text"], self.tool_actions["edit_text"]])

        m = mb.addMenu("签名与安全(&S)")
        m.addActions([self.tool_actions["stamp"], self.act_choose_sig])
        m.addSeparator()
        m.addAction(self.act_watermark)
        m.addSeparator()
        m.addActions([self.act_password, self.act_unpassword])

        m = mb.addMenu("帮助(&H)")
        m.addActions([self.act_help, self.act_about])
        self._update_recent()

    def _create_toolbars(self) -> None:
        tb = QToolBar("常用", self)
        tb.setObjectName("main_toolbar")
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        tb.setMovable(False)
        self.addToolBar(tb)
        tb.addActions([self.act_open, self.act_save])
        tb.addSeparator()
        tb.addActions([self.act_undo, self.act_redo])
        tb.addSeparator()
        tb.addAction(self.act_zoom_out)
        self.zoom_combo = QComboBox()
        self.zoom_combo.setEditable(True)
        self.zoom_combo.setMinimumWidth(100)
        for t in ("适合宽度", "适合页面", "50%", "75%", "100%", "125%", "150%", "200%", "300%", "400%"):
            self.zoom_combo.addItem(t)
        self.zoom_combo.activated[str].connect(self._zoom_from_combo)
        self.zoom_combo.lineEdit().returnPressed.connect(lambda: self._zoom_from_combo(self.zoom_combo.currentText()))
        tb.addWidget(self.zoom_combo)
        tb.addAction(self.act_zoom_in)
        tb.addSeparator()
        tb.addWidget(QLabel(" 页 "))
        self.page_spin = QSpinBox()
        self.page_spin.setMinimum(1)
        self.page_spin.setKeyboardTracking(False)
        self.page_spin.valueChanged.connect(lambda v: self.view.go_to_page(v - 1))
        tb.addWidget(self.page_spin)
        self.page_total = QLabel(" / 0 ")
        tb.addWidget(self.page_total)
        tb.addSeparator()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("查找文字（回车）")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMaximumWidth(220)
        self.search_edit.returnPressed.connect(lambda: self.search_step(1))
        self.search_edit.textChanged.connect(self._search_text_changed)
        tb.addWidget(self.search_edit)
        prev_btn = QToolButton()
        prev_btn.setText("▲")
        prev_btn.setToolTip("上一个")
        prev_btn.clicked.connect(lambda: self.search_step(-1))
        next_btn = QToolButton()
        next_btn.setText("▼")
        next_btn.setToolTip("下一个")
        next_btn.clicked.connect(lambda: self.search_step(1))
        tb.addWidget(prev_btn)
        tb.addWidget(next_btn)
        self.search_label = QLabel("")
        tb.addWidget(self.search_label)

        self.addToolBarBreak()
        tt = QToolBar("工具", self)
        tt.setObjectName("tool_toolbar")
        tt.setToolButtonStyle(Qt.ToolButtonTextOnly)
        tt.setMovable(False)
        self.addToolBar(tt)
        groups = [("select", "hand"), ("highlight", "underline", "strikeout"),
                  ("ink", "rect", "ellipse", "arrow", "note"), ("add_text", "edit_text"), ("stamp",)]
        for g in groups:
            for k in g:
                tt.addAction(self.tool_actions[k])
            tt.addSeparator()
        tt.addWidget(QLabel(" 颜色 "))
        self.color_btn = ColorButton(self.settings.color, title="批注颜色")
        self.color_btn.setToolTip("画笔、形状、下划线、删除线的颜色")
        self.color_btn.colorChanged.connect(self._set_color)
        tt.addWidget(self.color_btn)
        tt.addWidget(QLabel(" 高亮 "))
        self.hl_btn = ColorButton(self.settings.highlight_color, title="高亮颜色")
        self.hl_btn.colorChanged.connect(self._set_hl_color)
        tt.addWidget(self.hl_btn)
        tt.addWidget(QLabel(" 线宽 "))
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(0.5, 20)
        self.width_spin.setSingleStep(0.5)
        self.width_spin.setValue(self.settings.line_width)
        self.width_spin.valueChanged.connect(self._set_width)
        tt.addWidget(self.width_spin)

    # ======================= 设置 =======================

    def _sig_path(self) -> str:
        d = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, "signature.png")

    def _load_settings(self) -> None:
        def color(key, default):
            v = self.store.value(key)
            try:
                return tuple(float(x) for x in v) if v else default
            except (TypeError, ValueError):
                return default
        s = self.settings
        s.color = color("color", s.color)
        s.highlight_color = color("highlight_color", s.highlight_color)
        try:
            s.line_width = float(self.store.value("line_width", s.line_width))
        except (TypeError, ValueError):
            pass
        s.text_font_key = self.store.value("text_font_key") or None
        try:
            if os.path.isfile(self._sig_path()):
                with open(self._sig_path(), "rb") as f:
                    s.stamp_image = f.read()
        except OSError:
            pass

    def _save_settings(self) -> None:
        s = self.settings
        self.store.setValue("geometry", self.saveGeometry())
        self.store.setValue("color", list(s.color))
        self.store.setValue("highlight_color", list(s.highlight_color))
        self.store.setValue("line_width", s.line_width)
        if s.text_font_key:
            self.store.setValue("text_font_key", s.text_font_key)

    def _set_color(self, c) -> None:
        self.settings.color = c

    def _set_hl_color(self, c) -> None:
        self.settings.highlight_color = c

    def _set_width(self, w) -> None:
        self.settings.line_width = w

    def _last_dir(self) -> str:
        return self.store.value("last_dir", os.path.expanduser("~"))

    def _remember_dir(self, path: str) -> None:
        self.store.setValue("last_dir", os.path.dirname(os.path.abspath(path)))

    # ======================= 状态 =======================

    def status(self, text: str) -> None:
        self.statusBar().showMessage(text, 10000)

    def _update_state(self) -> None:
        d = self.document
        open_ = d.is_open
        for act in self._doc_actions:
            act.setEnabled(open_)
        self.act_undo.setEnabled(d.can_undo())
        self.act_redo.setEnabled(d.can_redo())
        self.act_undo.setText("撤销 " + d.undo_label() if d.can_undo() else "撤销")
        self.act_redo.setText("重做 " + d.redo_label() if d.can_redo() else "重做")
        self.act_unpassword.setEnabled(open_ and d.security is not None)
        if open_:
            self.setWindowTitle("%s%s%s - %s" % (d.title, " *" if d.modified else "",
                                                 "（已加密）" if d.security else "", APP_NAME))
            self.stack.setCurrentIndex(1)
        else:
            self.setWindowTitle(APP_NAME)
            self.stack.setCurrentIndex(0)

    def _on_doc_changed(self, pages) -> None:
        n = self.document.page_count
        self.page_spin.blockSignals(True)
        self.page_spin.setMaximum(max(1, n))
        self.page_spin.blockSignals(False)
        self.page_total.setText(" / %d " % n)
        if self._search_hits:
            self._clear_search_hits()
        self._on_page_changed(self.view.current_page)

    def _on_page_changed(self, index: int) -> None:
        n = self.document.page_count
        self.page_spin.blockSignals(True)
        self.page_spin.setValue(index + 1)
        self.page_spin.blockSignals(False)
        self.page_label.setText("第 %d / %d 页" % (index + 1, n) if n else "")
        self.thumbs.set_current(index)

    def _on_zoom_changed(self, z: float) -> None:
        text = "%d%%" % round(z * 100)
        self.zoom_label.setText("缩放 " + text)
        self.zoom_combo.setEditText(text)

    def _zoom_from_combo(self, text: str) -> None:
        text = text.strip()
        if text == "适合宽度":
            self.view.fit("width")
        elif text == "适合页面":
            self.view.fit("page")
        else:
            try:
                self.view.set_zoom(float(text.rstrip("%")) / 100.0)
            except ValueError:
                self._on_zoom_changed(self.view.zoom)

    def set_tool(self, key: str) -> None:
        if key == "stamp" and not self.settings.stamp_image:
            if not self.choose_signature():
                key = "select"
        self.tool_actions[key].setChecked(True)
        self.view.set_tool(self.tools[key])
        self.view.setFocus()

    # ======================= 文件 =======================

    def open_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "打开 PDF", self._last_dir(), "PDF 文件 (*.pdf *.PDF)")
        if path:
            self.open_file(path)

    def open_file(self, path: str) -> bool:
        if not self.maybe_save():
            return False
        if not os.path.isfile(path):
            QMessageBox.warning(self, APP_NAME, "文件不存在：\n%s" % path)
            self._remove_recent(path)
            return False
        password = None
        retry = False
        while True:
            try:
                QApplication.setOverrideCursor(Qt.WaitCursor)
                try:
                    self.document.open(path, password)
                finally:
                    QApplication.restoreOverrideCursor()
                break
            except PasswordRequired:
                dlg = PasswordDialog(self, os.path.basename(path), retry)
                if dlg.exec_() != PasswordDialog.Accepted:
                    return False
                password = dlg.password()
                retry = True
            except Exception as e:  # noqa: BLE001  打不开的文件很多种，统一提示
                QMessageBox.critical(self, APP_NAME, "无法打开文件：\n%s\n\n%s" % (path, e))
                return False
        self._remember_dir(path)
        self._add_recent(path)
        self.search_edit.clear()
        self.view.setFocus()
        self.status("已打开 %s，共 %d 页。" % (os.path.basename(path), self.document.page_count))
        if self.document.security:
            self.status("这个文件有密码保护，保存时会继续使用你输入的密码。可在“签名与安全”菜单里取消。")
        return True

    def save(self) -> bool:
        if not self.document.is_open:
            return False
        if not self.document.path:
            return self.save_as()
        return self._save_to(self.document.path)

    def save_as(self) -> bool:
        if not self.document.is_open:
            return False
        start = self.document.path or os.path.join(self._last_dir(), self.document.title)
        path, _ = QFileDialog.getSaveFileName(self, "另存为", start, "PDF 文件 (*.pdf)")
        if not path:
            return False
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        if self._save_to(path):
            self._remember_dir(path)
            self._add_recent(path)
            return True
        return False

    def _save_to(self, path: str) -> bool:
        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                self.document.save(path)
            finally:
                QApplication.restoreOverrideCursor()
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, APP_NAME, "保存失败：\n%s\n\n%s" % (path, e))
            return False
        self.status("已保存到 %s" % path)
        return True

    def maybe_save(self) -> bool:
        """有未保存的修改时询问。返回 False 表示用户取消。"""
        if not self.document.is_open or not self.document.modified:
            return True
        box = QMessageBox(QMessageBox.Question, APP_NAME, "「%s」有未保存的修改，要保存吗？" % self.document.title,
                          QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, self)
        box.button(QMessageBox.Save).setText("保存")
        box.button(QMessageBox.Discard).setText("不保存")
        box.button(QMessageBox.Cancel).setText("取消")
        r = box.exec_()
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def close_document(self) -> None:
        if self.maybe_save():
            self.document.close()
            self._update_recent()

    def closeEvent(self, event) -> None:
        if not self.maybe_save():
            event.ignore()
            return
        self._save_settings()
        event.accept()

    # 最近打开
    def _recent(self) -> List[str]:
        v = self.store.value("recent") or []
        if isinstance(v, str):
            v = [v]
        return [p for p in v if p]

    def _add_recent(self, path: str) -> None:
        path = os.path.abspath(path)
        items = [p for p in self._recent() if p != path]
        self.store.setValue("recent", [path] + items[:MAX_RECENT - 1])
        self._update_recent()

    def _remove_recent(self, path: str) -> None:
        self.store.setValue("recent", [p for p in self._recent() if p != path])
        self._update_recent()

    def _update_recent(self) -> None:
        self.recent_menu.clear()
        for p in self._recent():
            act = self.recent_menu.addAction(p)
            act.triggered.connect(lambda _c=False, p=p: self.open_file(p))
        self.recent_menu.setEnabled(bool(self._recent()))
        # 欢迎页上的最近文件
        while self.recent_box.count():
            w = self.recent_box.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        for p in self._recent()[:6]:
            b = QPushButton(os.path.basename(p))
            b.setToolTip(p)
            b.setFlat(True)
            b.setStyleSheet("color: #2a62bc; text-decoration: underline;")
            b.clicked.connect(lambda _c=False, p=p: self.open_file(p))
            self.recent_box.addWidget(b, 0, Qt.AlignCenter)

    # 拖入文件
    def dragEnterEvent(self, event) -> None:
        if any(u.toLocalFile().lower().endswith(".pdf") for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        files = [u.toLocalFile() for u in event.mimeData().urls() if u.toLocalFile().lower().endswith(".pdf")]
        if files:
            self.open_file(files[0])

    # ======================= 编辑、查找 =======================

    def copy_text(self) -> None:
        tool = self.view.tool
        if isinstance(tool, SelectTool) and tool.copy():
            return
        self.status("请先用“选择”工具拖动选中文字。")

    def focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def _search_text_changed(self, _t) -> None:
        if not self.search_edit.text():
            self._clear_search_hits()

    def _clear_search_hits(self) -> None:
        self._search_hits = []
        self._search_index = -1
        self._search_text = ""
        self.search_label.setText("")
        self.view.set_search_hits([], -1)

    def search_step(self, step: int) -> None:
        if not self.document.is_open:
            return
        text = self.search_edit.text().strip()
        if not text:
            return
        if text != self._search_text:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                hits = search_ops.search(self.document.doc, text)
            finally:
                QApplication.restoreOverrideCursor()
            self._search_text = text
            self._search_hits = hits
            # 从当前页开始找
            self._search_index = next((i for i, h in enumerate(hits) if h[0] >= self.view.current_page), 0) - step
        if not self._search_hits:
            self.search_label.setText(" 没找到 ")
            self.view.set_search_hits([], -1)
            return
        self._search_index = (self._search_index + step) % len(self._search_hits)
        self.search_label.setText(" %d / %d " % (self._search_index + 1, len(self._search_hits)))
        self.view.set_search_hits(self._search_hits, self._search_index)

    def goto_dialog(self) -> None:
        n, ok = QInputDialog.getInt(self, "跳转", "页码（1 - %d）：" % self.document.page_count,
                                    self.view.current_page + 1, 1, self.document.page_count)
        if ok:
            self.view.go_to_page(n - 1)

    # ======================= 页面管理 =======================

    def _target_pages(self) -> List[int]:
        sel = self.thumbs.selected_pages()
        return sel if sel else [self.view.current_page]

    def _thumb_actions(self) -> List[Optional[QAction]]:
        return [self.act_rot_left, self.act_rot_right, None, self.act_ins_blank, self.act_ins_image,
                self.act_ins_pdf, None, self.act_extract, None, self.act_del_pages]

    def page_context_actions(self) -> List[QAction]:
        return [self.act_rot_left, self.act_rot_right, self.act_ins_blank, self.act_del_pages]

    def _run(self, label: str, func, pages=None, uses_fonts=False) -> bool:
        """在可撤销的修改里执行 func(doc)，出错时提示并回滚。"""
        try:
            with self.document.edit(label, pages=pages, uses_fonts=uses_fonts) as doc:
                func(doc)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, APP_NAME, "%s失败：\n%s" % (label, e))
            return False
        return True

    def rotate(self, delta: int) -> None:
        pages = self._target_pages()
        self._run("旋转页面", lambda doc: page_ops.rotate_pages(doc, pages, delta))
        self.status("已旋转 %d 页。" % len(pages))

    def delete_pages(self) -> None:
        pages = self._target_pages()
        if len(pages) >= self.document.page_count:
            QMessageBox.information(self, APP_NAME, "不能删除全部页面。")
            return
        r = QMessageBox.question(self, APP_NAME, "确定删除第 %s 页吗？（可以按 Ctrl+Z 撤销）"
                                 % page_ops.format_ranges(pages))
        if r != QMessageBox.Yes:
            return
        if self._run("删除页面", lambda doc: page_ops.delete_pages(doc, pages)):
            self.view.go_to_page(min(pages[0], self.document.page_count - 1))

    def insert_blank(self) -> None:
        at = self.view.current_page + 1
        if self._run("插入空白页", lambda doc: page_ops.insert_blank(doc, at)):
            self.view.go_to_page(at)

    def insert_image_page(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择图片", self._last_dir(),
                                              "图片 (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)")
        if not path:
            return
        at = self.view.current_page + 1
        if self._run("插入图片页", lambda doc: page_ops.insert_image_page(doc, at, path)):
            self.view.go_to_page(at)

    def _open_other(self, path: str) -> Optional["fitz.Document"]:
        other = fitz.open(path)
        while other.needs_pass:
            pw, ok = QInputDialog.getText(self, "需要密码", "「%s」已加密，请输入密码：" % os.path.basename(path),
                                          QLineEdit.Password)
            if not ok:
                return None
            other.authenticate(pw)
        return other

    def insert_pdf(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择要插入的 PDF", self._last_dir(), "PDF 文件 (*.pdf *.PDF)")
        if not path:
            return
        try:
            other = self._open_other(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, APP_NAME, "无法打开：\n%s" % e)
            return
        if other is None:
            return
        at = self.view.current_page + 1
        if self._run("插入 PDF", lambda doc: page_ops.insert_pdf(doc, other, at)):
            self.status("已在第 %d 页后插入 %d 页。" % (at, other.page_count))
            self.view.go_to_page(at)

    def move_pages(self, pages: List[int], dest: int) -> None:
        result = []

        def do(doc):
            result.extend(page_ops.move_pages(doc, pages, dest))
        if self._run("移动页面", do) and result:
            self.view.go_to_page(result[0])

    def export_pages(self) -> None:
        default = page_ops.format_ranges(self.thumbs.selected_pages() or [self.view.current_page])
        text, ok = QInputDialog.getText(self, "导出页面", "要导出的页码（例如 1-3,5）：", QLineEdit.Normal, default)
        if not ok:
            return
        try:
            pages = page_ops.parse_ranges(text, self.document.page_count)
        except ValueError as e:
            QMessageBox.warning(self, APP_NAME, str(e))
            return
        base = os.path.splitext(self.document.title)[0]
        start = os.path.join(self._last_dir(), "%s_第%s页.pdf" % (base, page_ops.format_ranges(pages)))
        path, _ = QFileDialog.getSaveFileName(self, "导出到", start, "PDF 文件 (*.pdf)")
        if not path:
            return
        try:
            new = page_ops.extract(self.document.doc, pages)
            self.document.save_copy(new, path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, APP_NAME, "导出失败：\n%s" % e)
            return
        self.status("已导出 %d 页到 %s" % (len(pages), path))

    def merge(self) -> None:
        initial = [self.document.path] if self.document.is_open and self.document.path else []
        dlg = MergeDialog(self, self._last_dir(), initial)
        if dlg.exec_() != MergeDialog.Accepted:
            return
        paths = dlg.paths()
        out, _ = QFileDialog.getSaveFileName(self, "合并结果保存为", os.path.join(os.path.dirname(paths[0]), "合并.pdf"),
                                             "PDF 文件 (*.pdf)")
        if not out:
            return
        if not out.lower().endswith(".pdf"):
            out += ".pdf"
        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                merged = fitz.open()
                for p in paths:
                    src = self._open_other(p)
                    if src is None:
                        return
                    merged.insert_pdf(src)
                    src.close()
                merged.save(out, garbage=3, deflate=True)
            finally:
                QApplication.restoreOverrideCursor()
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, APP_NAME, "合并失败：\n%s" % e)
            return
        r = QMessageBox.question(self, APP_NAME, "已合并 %d 个文件，保存到：\n%s\n\n现在打开吗？" % (len(paths), out))
        if r == QMessageBox.Yes:
            self.open_file(out)

    def split(self) -> None:
        out_dir = os.path.dirname(self.document.path) if self.document.path else self._last_dir()
        dlg = SplitDialog(self, self.document.page_count, out_dir)
        if dlg.exec_() != SplitDialog.Accepted:
            return
        mode, value, out_dir = dlg.values()
        try:
            groups = page_ops.split_groups(self.document.doc, mode, value)
            if not os.path.isdir(out_dir):
                raise ValueError("文件夹不存在：%s" % out_dir)
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                base = os.path.splitext(self.document.title)[0]
                paths = page_ops.split(self.document.doc, groups, out_dir, base)
            finally:
                QApplication.restoreOverrideCursor()
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, APP_NAME, "拆分失败：\n%s" % e)
            return
        r = QMessageBox.question(self, APP_NAME, "已拆分成 %d 个文件，保存在：\n%s\n\n打开这个文件夹吗？"
                                 % (len(paths), out_dir))
        if r == QMessageBox.Yes:
            QDesktopServices.openUrl(QUrl.fromLocalFile(out_dir))

    # ======================= 签名与安全 =======================

    def choose_signature(self) -> bool:
        dlg = SignatureDialog(self, self._last_dir())
        if dlg.exec_() != SignatureDialog.Accepted or not dlg.image:
            return False
        self.settings.stamp_image = dlg.image
        try:
            with open(self._sig_path(), "wb") as f:
                f.write(dlg.image)
        except OSError:
            pass
        self.status("签名已更新。选择“签名”工具后在页面上单击或拖框放置。")
        return True

    def add_watermark(self) -> None:
        dlg = WatermarkDialog(self, self.view.current_page)
        if dlg.exec_() != WatermarkDialog.Accepted:
            return
        v = dlg.values()
        try:
            pages = page_ops.parse_ranges(v["pages"], self.document.page_count)
        except ValueError as e:
            QMessageBox.warning(self, APP_NAME, str(e))
            return
        spec = fonts.pick_font_for_text(v["spec"], v["text"])
        ok = self._run("添加水印", lambda doc: watermark_ops.add_text_watermark(
            doc, pages, v["text"], spec, fontsize=v["fontsize"], color=v["color"], opacity=v["opacity"],
            angle=v["angle"], tiled=v["tiled"]), pages=pages, uses_fonts=spec.kind != "base14")
        if ok:
            self.status("已给 %d 页加上水印。" % len(pages))

    def set_password(self) -> None:
        dlg = SecurityDialog(self, self.document.security)
        if dlg.exec_() != SecurityDialog.Accepted:
            return
        self.document.set_security(dlg.security())
        if QMessageBox.question(self, APP_NAME, "密码在保存后生效。现在保存吗？") == QMessageBox.Yes:
            self.save()

    def remove_password(self) -> None:
        self.document.set_security(None)
        if QMessageBox.question(self, APP_NAME, "已取消密码，保存后生效。现在保存吗？") == QMessageBox.Yes:
            self.save()

    # ======================= 帮助 =======================

    def show_help(self) -> None:
        QMessageBox.information(self, "使用说明", HELP_TEXT)

    def show_about(self) -> None:
        QMessageBox.about(self, "关于", "<b>%s</b><p>基于 PyQt5 和 PyMuPDF（MuPDF %s）。</p>"
                          "<p>本软件以 AGPL-3.0 许可证开源。<br>https://github.com/wenyuye001-lang/pdf-edit</p>"
                          "<p style='color:#888'>PyMuPDF %s，Qt %s，Python %s，运行方式：%s</p>"
                          % (APP_NAME, fitz.VersionFitz, fitz.VersionBind, QT_VERSION_STR,
                             sys.version.split()[0], os.environ.get("PDF_EDIT_RUN_MODE", "源码")))
