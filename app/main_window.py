"""主窗口：菜单、工具栏、缩略图、页面视图、状态栏，以及各项功能的入口。"""
from __future__ import annotations

import os
import sys
from typing import Dict, List, Optional

import fitz
from PyQt5.QtCore import QT_VERSION_STR, QSettings, QSize, QStandardPaths, Qt, QUrl
from PyQt5.QtGui import QColor, QDesktopServices, QIcon, QKeySequence
from PyQt5.QtWidgets import (QAction, QActionGroup, QApplication, QComboBox, QDockWidget,
                             QDoubleSpinBox, QFileDialog, QFrame, QGraphicsDropShadowEffect,
                             QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu,
                             QMessageBox, QPushButton, QSizePolicy, QSpinBox, QStackedWidget,
                             QStyle, QToolBar, QToolButton, QVBoxLayout, QWidget)

from app import fonts
from app.icons import get_icon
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
便签点一下即可。用“选择”工具点中批注后，可以拖动、按 Delete 删除，双击或右键编辑带格式的批注内容、改颜色。</p>
<p><b>添加文字</b>：选“添加文字”，在页面上单击或拖出一个文本框，输入或粘贴文字，可设置字体、字号、颜色、
粗体、斜体、下划线、删除线、对齐、行距和自动换行。写好的文字框用“添加文字”或“选择”工具点中后，
拖动框内可移动，拖左右中点或四个角可调整框宽并实时自动换行，按住 Shift 拖四个角可等比缩放字号，
方向键微调位置，双击修改内容与格式，按 Delete 删除。</p>
<p><b>修改文字</b>：选“修改文字”，鼠标移到文字上会出现蓝框，点击后修改。每次修改一段同样式的文字，
不会重新排版整段。扫描件可点绿色识别框或拖框选择一行，核对预览后应用。
图片原文会被覆盖，不能用于保密脱敏。</p>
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
        self.dock.setTitleBarWidget(self._dock_title_bar())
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
        self.page_label.setObjectName("statusPill")
        self.zoom_label = QLabel()
        self.zoom_label.setObjectName("statusPill")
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

    def _dock_title_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("dockTitle")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 7, 8, 7)
        lbl = QLabel("页面")
        lbl.setStyleSheet("font-size: 12px; font-weight: 600; color: #6E6E73;")
        lay.addWidget(lbl)
        lay.addStretch(1)
        close_btn = QToolButton()
        close_btn.setObjectName("iconOnlyBtn")
        close_btn.setIcon(get_icon("close", 14, color="#6E6E73"))
        close_btn.setToolTip("隐藏缩略图 (F4)")
        close_btn.setFixedSize(24, 24)
        close_btn.clicked.connect(self.dock.hide)
        lay.addWidget(close_btn)
        return bar

    def _welcome_widget(self) -> QWidget:
        w = QWidget()
        w.setObjectName("welcomeBg")
        outer = QVBoxLayout(w)
        outer.setContentsMargins(40, 40, 40, 40)
        outer.addStretch(2)

        card = QFrame()
        card.setObjectName("welcomeCard")
        card.setFixedWidth(440)
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(36)
        shadow.setOffset(0, 10)
        shadow.setColor(QColor(0, 0, 0, 18))
        card.setGraphicsEffect(shadow)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(40, 42, 40, 36)
        lay.setSpacing(10)

        badge = QLabel()
        badge.setPixmap(get_icon("pdf_badge", 52).pixmap(52, 52))
        badge.setAlignment(Qt.AlignCenter)
        lay.addWidget(badge)
        lay.addSpacing(4)

        title = QLabel("PDF 编辑器")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 26px; font-weight: 700; color: #1D1D1F; letter-spacing: 0.5px;")
        lay.addWidget(title)

        sub = QLabel("简洁、流畅的 PDF 阅读与编辑体验")
        sub.setAlignment(Qt.AlignCenter)
        sub.setStyleSheet("font-size: 13px; color: #6E6E73;")
        lay.addWidget(sub)
        lay.addSpacing(18)

        btn = QPushButton("  打开 PDF 文件")
        btn.setObjectName("heroBtn")
        btn.setIcon(get_icon("open", 16, color="#FFFFFF"))
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedSize(216, 40)
        btn.clicked.connect(self.open_dialog)
        lay.addWidget(btn, 0, Qt.AlignCenter)

        tip = QLabel("或将 PDF 文件直接拖放到窗口中")
        tip.setAlignment(Qt.AlignCenter)
        tip.setStyleSheet("color: #86868B; font-size: 12px; margin-top: 4px;")
        lay.addWidget(tip)

        self.recent_sep = QFrame()
        self.recent_sep.setFixedHeight(1)
        self.recent_sep.setStyleSheet("background-color: #EBEBF0; margin-top: 14px; margin-bottom: 6px;")
        lay.addWidget(self.recent_sep)

        self.recent_title = QLabel("最近打开")
        self.recent_title.setStyleSheet("font-size: 11px; font-weight: 600; color: #86868B; padding-left: 4px;")
        lay.addWidget(self.recent_title)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(2)
        lay.addLayout(self.recent_box)

        outer.addWidget(card, 0, Qt.AlignCenter)
        outer.addStretch(3)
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
        self.act_open = a("打开", self.open_dialog, QKeySequence.Open, get_icon("open"), needs_doc=False, tip="打开 PDF 文件")
        self.act_save = a("保存", self.save, QKeySequence.Save, get_icon("save"), tip="保存当前文档")
        self.act_save_as = a("另存为…", self.save_as, "Ctrl+Shift+S", get_icon("save"))
        self.act_merge = a("合并 PDF…", self.merge, needs_doc=False)
        self.act_split = a("拆分当前文档…", self.split)
        self.act_export = a("导出页面…", self.export_pages)
        self.act_close = a("关闭", self.close_document, "Ctrl+W")
        self.act_quit = a("退出", self.close, "Ctrl+Q", needs_doc=False)

        self.act_undo = a("撤销", self.document.undo, QKeySequence.Undo, get_icon("undo"))
        self.act_redo = a("重做", self.document.redo, ["Ctrl+Y", "Ctrl+Shift+Z"], get_icon("redo"))
        self.act_copy = a("复制所选文字", self.copy_text, QKeySequence.Copy)
        self.act_find = a("查找", self.focus_search, QKeySequence.Find)

        self.act_zoom_in = a("放大", self.view.zoom_in, ["Ctrl+=", "Ctrl++"], get_icon("zoom_in"), tip="放大页面 (Ctrl++)")
        self.act_zoom_out = a("缩小", self.view.zoom_out, "Ctrl+-", get_icon("zoom_out"), tip="缩小页面 (Ctrl+-)")
        self.act_fit_width = a("适合宽度", lambda: self.view.fit("width"), "Ctrl+1")
        self.act_fit_page = a("适合页面", lambda: self.view.fit("page"), "Ctrl+2")
        self.act_actual = a("实际大小", lambda: self.view.set_zoom(1.0), "Ctrl+0")
        self.act_goto = a("跳转到页…", self.goto_dialog, "Ctrl+G")
        self.act_thumbs = self.dock.toggleViewAction()
        self.act_thumbs.setText("缩略图")
        self.act_thumbs.setIcon(get_icon("sidebar"))
        self.act_thumbs.setToolTip("显示/隐藏左侧页面缩略图 (F4)")
        self.act_thumbs.setShortcut(QKeySequence("F4"))

        self.act_rot_left = a("向左旋转", lambda: self.rotate(-90), "Ctrl+Shift+L", get_icon("rotate_left"))
        self.act_rot_right = a("向右旋转", lambda: self.rotate(90), "Ctrl+Shift+R", get_icon("rotate_right"))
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
            ("edit_text", "修改文字", "E", "点击蓝框修改原文，点绿框或拖框修改图片文字"),
            ("stamp", "签名", "S", "放置手写签名或图片印章"),
        ]
        for key, text, sc, tip in specs:
            act = a(text, lambda k=key: self.set_tool(k), sc, icon=get_icon(key), checkable=True, tip=tip)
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

    def _toolbar_spacer(self) -> QWidget:
        sp = QWidget()
        sp.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        return sp

    def _icon_btn(self, action: QAction) -> QToolButton:
        b = QToolButton()
        b.setObjectName("iconOnlyBtn")
        b.setDefaultAction(action)
        b.setToolButtonStyle(Qt.ToolButtonIconOnly)
        b.setIconSize(QSize(18, 18))
        b.setFixedSize(32, 30)
        return b

    def _group_menu_btn(self, keys: tuple, fallback_title: str) -> QToolButton:
        btn = QToolButton()
        btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        btn.setIconSize(QSize(16, 16))
        btn.setPopupMode(QToolButton.MenuButtonPopup)
        menu = QMenu(btn)
        for k in keys:
            menu.addAction(self.tool_actions[k])
        btn.setMenu(menu)
        btn.setDefaultAction(self.tool_actions[keys[0]])
        btn.setToolTip(fallback_title)
        return btn

    def _create_toolbars(self) -> None:
        tb = QToolBar("常用", self)
        tb.setObjectName("main_toolbar")
        tb.setIconSize(QSize(17, 17))
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        tb.setMovable(False)
        self.addToolBar(tb)
        self.main_toolbar = tb

        # 左侧：侧边栏、打开、保存、撤销、重做
        tb.addWidget(self._icon_btn(self.act_thumbs))
        tb.addSeparator()
        tb.addActions([self.act_open, self.act_save])
        tb.addSeparator()
        tb.addWidget(self._icon_btn(self.act_undo))
        tb.addWidget(self._icon_btn(self.act_redo))

        # 中央：缩放与页码
        tb.addWidget(self._toolbar_spacer())
        tb.addWidget(self._icon_btn(self.act_zoom_out))
        self.zoom_combo = QComboBox()
        self.zoom_combo.setEditable(True)
        self.zoom_combo.setFixedWidth(104)
        for t in ("适合宽度", "适合页面", "50%", "75%", "100%", "125%", "150%", "200%", "300%", "400%"):
            self.zoom_combo.addItem(t)
        self.zoom_combo.activated[str].connect(self._zoom_from_combo)
        self.zoom_combo.lineEdit().returnPressed.connect(lambda: self._zoom_from_combo(self.zoom_combo.currentText()))
        tb.addWidget(self.zoom_combo)
        tb.addWidget(self._icon_btn(self.act_zoom_in))
        tb.addSeparator()
        self.page_spin = QSpinBox()
        self.page_spin.setMinimum(1)
        self.page_spin.setFixedWidth(68)
        self.page_spin.setKeyboardTracking(False)
        self.page_spin.valueChanged.connect(lambda v: self.view.go_to_page(v - 1))
        tb.addWidget(self.page_spin)
        self.page_total = QLabel(" / 0 页")
        self.page_total.setStyleSheet("color: #6E6E73; padding: 0 4px;")
        tb.addWidget(self.page_total)

        # 右侧：Apple 胶囊搜索框
        tb.addWidget(self._toolbar_spacer())
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("searchInput")
        self.search_edit.setPlaceholderText("查找文档内容…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedWidth(200)
        self.search_edit.returnPressed.connect(lambda: self.search_step(1))
        self.search_edit.textChanged.connect(self._search_text_changed)
        tb.addWidget(self.search_edit)
        prev_btn = QToolButton()
        prev_btn.setObjectName("iconOnlyBtn")
        prev_btn.setIcon(get_icon("prev", 16))
        prev_btn.setToolTip("上一个匹配")
        prev_btn.setFixedSize(28, 28)
        prev_btn.clicked.connect(lambda: self.search_step(-1))
        next_btn = QToolButton()
        next_btn.setObjectName("iconOnlyBtn")
        next_btn.setIcon(get_icon("next", 16))
        next_btn.setToolTip("下一个匹配")
        next_btn.setFixedSize(28, 28)
        next_btn.clicked.connect(lambda: self.search_step(1))
        tb.addWidget(prev_btn)
        tb.addWidget(next_btn)
        self.search_label = QLabel("")
        self.search_label.setStyleSheet("color: #6E6E73; padding-left: 2px;")
        tb.addWidget(self.search_label)

        # ---- 第二排：精简工具栏（全部控件完整显示，绝不截断） ----
        self.addToolBarBreak()
        tt = QToolBar("工具", self)
        tt.setObjectName("tool_toolbar")
        tt.setIconSize(QSize(16, 16))
        tt.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        tt.setMovable(False)
        self.addToolBar(tt)
        self.tool_toolbar = tt

        tt.addActions([self.tool_actions["select"], self.tool_actions["hand"]])
        tt.addSeparator()
        tt.addActions([self.tool_actions["add_text"], self.tool_actions["edit_text"]])
        tt.addSeparator()
        tt.addAction(self.tool_actions["highlight"])
        self._markup_btn = self._group_menu_btn(("underline", "strikeout"), "下划线 / 删除线")
        tt.addWidget(self._markup_btn)
        tt.addSeparator()
        tt.addAction(self.tool_actions["ink"])
        self._shape_btn = self._group_menu_btn(("rect", "ellipse", "arrow", "line"), "矩形 / 椭圆 / 箭头 / 直线")
        tt.addWidget(self._shape_btn)
        tt.addActions([self.tool_actions["note"], self.tool_actions["stamp"]])

        tt.addWidget(self._toolbar_spacer())
        lbl_c = QLabel("颜色")
        lbl_c.setStyleSheet("color: #6E6E73; padding-right: 4px;")
        tt.addWidget(lbl_c)
        self.color_btn = ColorButton(self.settings.color, title="批注颜色")
        self.color_btn.setToolTip("画笔、形状、下划线、删除线的颜色")
        self.color_btn.colorChanged.connect(self._set_color)
        tt.addWidget(self.color_btn)
        lbl_h = QLabel("  高亮")
        lbl_h.setStyleSheet("color: #6E6E73; padding-right: 4px;")
        tt.addWidget(lbl_h)
        self.hl_btn = ColorButton(self.settings.highlight_color, title="高亮颜色")
        self.hl_btn.colorChanged.connect(self._set_hl_color)
        tt.addWidget(self.hl_btn)
        lbl_w = QLabel("  线宽")
        lbl_w.setStyleSheet("color: #6E6E73; padding-right: 4px;")
        tt.addWidget(lbl_w)
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(0.5, 20)
        self.width_spin.setSingleStep(0.5)
        self.width_spin.setFixedWidth(84)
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
        undo_txt = "撤销 " + d.undo_label() if d.can_undo() else "撤销"
        redo_txt = "重做 " + d.redo_label() if d.can_redo() else "重做"
        self.act_undo.setText(undo_txt)
        self.act_undo.setToolTip(undo_txt + " (Ctrl+Z)")
        self.act_redo.setText(redo_txt)
        self.act_redo.setToolTip(redo_txt + " (Ctrl+Y)")
        self.act_unpassword.setEnabled(open_ and d.security is not None)
        self.page_label.setVisible(open_)
        self.zoom_label.setVisible(open_)
        self.main_toolbar.setVisible(open_)
        self.tool_toolbar.setVisible(open_)
        if open_:
            self.setWindowTitle("%s%s%s - %s" % (d.title, " *" if d.modified else "",
                                                 "（已加密）" if d.security else "", APP_NAME))
            if self.stack.currentIndex() != 1:
                self.stack.setCurrentIndex(1)
                self.dock.show()
        else:
            self.setWindowTitle(APP_NAME)
            self.stack.setCurrentIndex(0)
            self.dock.hide()

    def _on_doc_changed(self, pages) -> None:
        n = self.document.page_count
        self.page_spin.blockSignals(True)
        self.page_spin.setMaximum(max(1, n))
        self.page_spin.blockSignals(False)
        self.page_total.setText(" / %d 页" % n)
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
        if key in ("underline", "strikeout"):
            self._markup_btn.setDefaultAction(self.tool_actions[key])
        elif key in ("rect", "ellipse", "arrow", "line"):
            self._shape_btn.setDefaultAction(self.tool_actions[key])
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
        recents = self._recent()[:5]
        self.recent_sep.setVisible(bool(recents))
        self.recent_title.setVisible(bool(recents))
        for p in recents:
            b = QPushButton("  " + os.path.basename(p))
            b.setObjectName("recentItem")
            b.setIcon(get_icon("pdf_badge", 15))
            b.setToolTip(p)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _c=False, p=p: self.open_file(p))
            self.recent_box.addWidget(b)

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
