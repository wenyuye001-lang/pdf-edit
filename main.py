#!/usr/bin/env python3
"""PDF 编辑器入口。用法：python3 main.py [文件.pdf]"""
from __future__ import annotations

import datetime
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# 打包安装时，PyMuPDF 放在 lib/ 目录里
_lib = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib")
if os.path.isdir(_lib):
    sys.path.insert(0, _lib)


def _log_path() -> str:
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    d = os.path.join(base, "pdf-edit")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        d = os.path.expanduser("~")
    return os.path.join(d, "error.log")


def _install_excepthook() -> None:
    """未处理的错误写进日志并提示，程序不退出（PyQt5 默认会直接结束程序）。"""

    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        path = _log_path()
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write("\n==== %s ====\n%s" % (datetime.datetime.now().isoformat(" ", "seconds"), text))
        except OSError:
            pass
        sys.__stderr__.write(text) if sys.__stderr__ else None
        try:
            from PyQt5.QtWidgets import QApplication, QMessageBox
            if QApplication.instance() is not None:
                QMessageBox.warning(None, "PDF 编辑器", "操作出错：%s\n\n详细信息已写入：\n%s" % (exc, path))
        except Exception:
            pass

    sys.excepthook = hook


def main() -> int:
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication

    _install_excepthook()
    if hasattr(Qt, "AA_EnableHighDpiScaling"):
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    if hasattr(Qt, "AA_UseHighDpiPixmaps"):
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)
    app.setApplicationName("PDF 编辑器")
    app.setOrganizationName("pdf-edit")
    from app.theme import apply_theme
    apply_theme(app)
    from PyQt5.QtGui import QIcon
    icon = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app", "icon.png")
    if os.path.isfile(icon):
        app.setWindowIcon(QIcon(icon))

    from app.main_window import MainWindow

    win = MainWindow()
    win.show()
    files = [a for a in sys.argv[1:] if not a.startswith("-")]
    if files:
        win.open_file(files[0])
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
