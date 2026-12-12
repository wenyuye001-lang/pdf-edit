"""Apple.com / macOS 极简风全局主题：纯净留白、纤细发丝分割线、苹果蓝主按钮、
修复所有 SpinBox / ComboBox 箭头绘制，确保 Windows 与银河麒麟下一致精致。"""
from __future__ import annotations

import sys

from PyQt5.QtGui import QColor, QFont, QPalette
from PyQt5.QtWidgets import QApplication

from app.icons import ensure_ui_arrows

_STYLESHEET_TMPL = """
/* ========== 全局基础（Apple HIG Light） ========== */
QMainWindow, QDialog {
    background-color: #F5F5F7;
    color: #1D1D1F;
}

QWidget {
    color: #1D1D1F;
    selection-background-color: #D2E6FC;
    selection-color: #1D1D1F;
}

QLabel {
    background: transparent;
}

QToolTip {
    background-color: #1D1D1F;
    color: #FFFFFF;
    border: none;
    border-radius: 6px;
    padding: 5px 9px;
    font-size: 12px;
}

/* ========== 菜单栏与下拉菜单 ========== */
QMenuBar {
    background-color: #FFFFFF;
    border-bottom: 1px solid #EBEBF0;
    padding: 3px 10px;
    spacing: 4px;
}

QMenuBar::item {
    background: transparent;
    padding: 4px 10px;
    border-radius: 6px;
    color: #1D1D1F;
}

QMenuBar::item:selected, QMenuBar::item:pressed {
    background-color: #F2F2F7;
    color: #0071E3;
}

QMenu {
    background-color: #FFFFFF;
    border: 1px solid #E5E5EA;
    border-radius: 10px;
    padding: 5px;
}

QMenu::item {
    padding: 6px 26px 6px 12px;
    border-radius: 6px;
    color: #1D1D1F;
}

QMenu::item:selected {
    background-color: #0071E3;
    color: #FFFFFF;
}

QMenu::item:disabled {
    color: #AEAEB2;
}

QMenu::separator {
    height: 1px;
    background: #EBEBF0;
    margin: 4px 8px;
}

/* ========== 顶部工具栏 ========== */
QToolBar {
    background-color: #FFFFFF;
    border: none;
    border-bottom: 1px solid #EBEBF0;
    padding: 5px 12px;
    spacing: 4px;
}

QToolBar#tool_toolbar {
    background-color: #FAFAFC;
    border-bottom: 1px solid #E5E5EA;
    padding: 5px 12px;
    spacing: 4px;
}

QToolBar::separator {
    background-color: #E5E5EA;
    width: 1px;
    margin: 6px 8px;
}

QToolButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 5px 9px;
    color: #1D1D1F;
}

QToolButton#iconOnlyBtn {
    padding: 0px;
}

QToolButton[popupMode="1"] {
    padding-right: 20px;
}

QToolButton::menu-button {
    border: none;
    width: 16px;
    border-top-right-radius: 7px;
    border-bottom-right-radius: 7px;
}

QToolButton::menu-arrow {
    image: url("__DOWN__");
    width: 9px;
    height: 9px;
}

QToolButton:hover {
    background-color: #F2F2F7;
    color: #1D1D1F;
}

QToolButton:pressed {
    background-color: #E5E5EA;
}

QToolButton:checked {
    background-color: #EBF3FD;
    border: 1px solid #B6D7FA;
    color: #0071E3;
}

QToolButton:checked:hover {
    background-color: #DDEBFB;
}

QToolButton:disabled {
    color: #AEAEB2;
    background-color: transparent;
    border-color: transparent;
}

/* ========== 按钮（Apple 极简圆角与胶囊主按钮） ========== */
QPushButton {
    background-color: #FFFFFF;
    border: 1px solid #D2D2D7;
    border-radius: 8px;
    padding: 6px 16px;
    color: #1D1D1F;
    min-height: 20px;
}

QPushButton:hover {
    background-color: #F5F5F7;
    border-color: #C7C7CC;
}

QPushButton:pressed {
    background-color: #E5E5EA;
}

QPushButton:disabled {
    background-color: #F5F5F7;
    border-color: #E5E5EA;
    color: #AEAEB2;
}

QPushButton[primary="true"], QDialogButtonBox QPushButton:default {
    background-color: #0071E3;
    border: 1px solid #0071E3;
    border-radius: 15px;
    color: #FFFFFF;
    font-weight: 600;
    padding: 6px 20px;
}

QPushButton[primary="true"]:hover, QDialogButtonBox QPushButton:default:hover {
    background-color: #0077ED;
    border-color: #0077ED;
}

QPushButton[primary="true"]:pressed, QDialogButtonBox QPushButton:default:pressed {
    background-color: #0066CC;
    border-color: #0066CC;
}

QDialogButtonBox QPushButton {
    border-radius: 15px;
    min-width: 72px;
    padding: 6px 18px;
}

QPushButton#heroBtn {
    background-color: #0071E3;
    border: 1px solid #0071E3;
    border-radius: 18px;
    color: #FFFFFF;
    font-size: 14px;
    font-weight: 600;
    padding: 0px 24px;
    min-height: 40px;
}

QPushButton#heroBtn:hover {
    background-color: #0077ED;
}

QPushButton#heroBtn:pressed {
    background-color: #0066CC;
}

/* ========== 输入框、下拉框、数字微调框（完整自定义箭头，绝不截断） ========== */
QLineEdit {
    background-color: #FFFFFF;
    border: 1px solid #D2D2D7;
    border-radius: 8px;
    padding: 4px 10px;
    color: #1D1D1F;
    min-height: 22px;
}

QLineEdit:hover {
    border-color: #AEAEB2;
}

QLineEdit:focus {
    border: 1.5px solid #0071E3;
    background-color: #FFFFFF;
}

QLineEdit#searchInput {
    background-color: #F5F5F7;
    border: 1px solid #E5E5EA;
    border-radius: 14px;
    padding: 3px 12px;
    min-height: 22px;
}

QLineEdit#searchInput:hover {
    background-color: #EFEFF4;
    border-color: #D2D2D7;
}

QLineEdit#searchInput:focus {
    background-color: #FFFFFF;
    border: 1.5px solid #0071E3;
}

QComboBox {
    background-color: #FFFFFF;
    border: 1px solid #D2D2D7;
    border-radius: 8px;
    padding: 4px 22px 4px 9px;
    color: #1D1D1F;
    min-height: 22px;
}

QComboBox:hover {
    border-color: #AEAEB2;
}

QComboBox:focus, QComboBox:on {
    border: 1.5px solid #0071E3;
}

QComboBox:disabled {
    background-color: #F5F5F7;
    color: #AEAEB2;
    border-color: #E5E5EA;
}

QComboBox::drop-down {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 24px;
    border: none;
    background: transparent;
}

QComboBox::down-arrow {
    image: url("__DOWN__");
    width: 10px;
    height: 10px;
}

QComboBox::down-arrow:disabled {
    image: url("__DOWN_DIS__");
}

QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    border: 1px solid #D2D2D7;
    border-radius: 8px;
    padding: 4px;
    selection-background-color: #0071E3;
    selection-color: #FFFFFF;
    outline: 0;
}

QSpinBox, QDoubleSpinBox {
    background-color: #FFFFFF;
    border: 1px solid #D2D2D7;
    border-radius: 8px;
    padding: 4px 24px 4px 8px;
    color: #1D1D1F;
    min-height: 22px;
}

QSpinBox:hover, QDoubleSpinBox:hover {
    border-color: #AEAEB2;
}

QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1.5px solid #0071E3;
}

QSpinBox:disabled, QDoubleSpinBox:disabled {
    background-color: #F5F5F7;
    color: #AEAEB2;
    border-color: #E5E5EA;
}

QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 20px;
    margin: 2px 2px 0px 0px;
    border-left: 1px solid #EBEBF0;
    border-top-right-radius: 6px;
    background: transparent;
}

QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 20px;
    margin: 0px 2px 2px 0px;
    border-left: 1px solid #EBEBF0;
    border-bottom-right-radius: 6px;
    background: transparent;
}

QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {
    background: #EFEFF4;
}

QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed,
QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed {
    background: #E5E5EA;
}

QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
    image: url("__UP_SM__");
    width: 9px;
    height: 7px;
}

QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    image: url("__DOWN_SM__");
    width: 9px;
    height: 7px;
}

QSpinBox::up-arrow:disabled, QDoubleSpinBox::up-arrow:disabled {
    image: url("__UP_SM_DIS__");
}

QSpinBox::down-arrow:disabled, QDoubleSpinBox::down-arrow:disabled {
    image: url("__DOWN_SM_DIS__");
}

/* ========== 多行编辑框 ========== */
QTextEdit, QPlainTextEdit {
    background-color: #FFFFFF;
    border: 1px solid #D2D2D7;
    border-radius: 10px;
    padding: 8px;
    color: #1D1D1F;
}

QTextEdit:focus, QPlainTextEdit:focus {
    border: 1.5px solid #0071E3;
}

/* ========== 复选框与单选框 ========== */
QCheckBox, QRadioButton {
    spacing: 6px;
    color: #1D1D1F;
}

QCheckBox:disabled, QRadioButton:disabled {
    color: #AEAEB2;
}

/* ========== 侧边栏标题与状态栏 ========== */
QWidget#dockTitle {
    background-color: #FAFAFC;
    border-bottom: 1px solid #EBEBF0;
    border-right: 1px solid #EBEBF0;
}

QStatusBar {
    background-color: #FFFFFF;
    border-top: 1px solid #EBEBF0;
    color: #6E6E73;
    padding: 3px 12px;
}

QStatusBar::item {
    border: none;
}

QLabel#statusPill {
    background-color: #F5F5F7;
    border-radius: 10px;
    padding: 2px 10px;
    color: #6E6E73;
    margin-left: 6px;
}

/* ========== 对话框格式卡片 ========== */
QFrame#fmtBar {
    background-color: #FFFFFF;
    border: 1px solid #E5E5EA;
    border-radius: 12px;
}

QToolButton#fmtBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px 8px;
    min-height: 22px;
    color: #1D1D1F;
}

QToolButton#fmtBtn:hover {
    background-color: #F2F2F7;
}

QToolButton#fmtBtn:checked {
    background-color: #EBF3FD;
    border: 1px solid #B6D7FA;
    color: #0071E3;
}

/* ========== 欢迎页（Apple.com 极简风格） ========== */
QWidget#welcomeBg {
    background-color: #F5F5F7;
}

QFrame#welcomeCard {
    background-color: #FFFFFF;
    border: 1px solid #EBEBF0;
    border-radius: 22px;
}

QPushButton#recentItem {
    background-color: transparent;
    border: none;
    border-radius: 8px;
    padding: 7px 12px;
    text-align: left;
    color: #1D1D1F;
}

QPushButton#recentItem:hover {
    background-color: #F5F5F7;
    color: #0071E3;
}

/* ========== 极简细滚动条 ========== */
QScrollBar:vertical {
    background: transparent;
    width: 9px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background: #C7C7CC;
    border-radius: 4px;
    min-height: 30px;
}

QScrollBar::handle:vertical:hover {
    background: #8E8E93;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none;
    height: 0px;
}

QScrollBar:horizontal {
    background: transparent;
    height: 9px;
    margin: 2px;
}

QScrollBar::handle:horizontal {
    background: #C7C7CC;
    border-radius: 4px;
    min-width: 30px;
}

QScrollBar::handle:horizontal:hover {
    background: #8E8E93;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: none;
    width: 0px;
}
"""


def build_stylesheet() -> str:
    arrows = ensure_ui_arrows()
    return (
        _STYLESHEET_TMPL
        .replace("__DOWN__", arrows["down"])
        .replace("__DOWN_DIS__", arrows["down_disabled"])
        .replace("__UP_SM__", arrows["up_sm"])
        .replace("__DOWN_SM__", arrows["down_sm"])
        .replace("__UP_SM_DIS__", arrows["up_sm_dis"])
        .replace("__DOWN_SM_DIS__", arrows["down_sm_dis"])
    )


def apply_theme(app: QApplication) -> None:
    """应用 Apple.com / macOS 极简风浅色主题。"""
    app.setStyle("Fusion")
    pal = app.palette()
    pal.setColor(QPalette.Window, QColor("#F5F5F7"))
    pal.setColor(QPalette.WindowText, QColor("#1D1D1F"))
    pal.setColor(QPalette.Base, QColor("#FFFFFF"))
    pal.setColor(QPalette.AlternateBase, QColor("#FAFAFC"))
    pal.setColor(QPalette.Text, QColor("#1D1D1F"))
    pal.setColor(QPalette.Button, QColor("#FFFFFF"))
    pal.setColor(QPalette.ButtonText, QColor("#1D1D1F"))
    pal.setColor(QPalette.Highlight, QColor("#0071E3"))
    pal.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    app.setPalette(pal)

    if sys.platform.startswith("win"):
        app.setFont(QFont("Microsoft YaHei UI", 9))
    app.setStyleSheet(build_stylesheet())
