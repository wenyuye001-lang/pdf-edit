"""文字编辑框与批注富文本编辑框的界面行为测试。"""
from __future__ import annotations

import os

import fitz
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QMimeData, Qt
from PyQt5.QtGui import QTextCursor
from PyQt5.QtWidgets import QApplication, QTextEdit

from app import fonts
from app.dialogs.annot_dialog import AnnotContentDialog
from app.dialogs.text_dialog import TextDialog
from app.ops import annots


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_text_dialog_paste_preserves_all_content_and_formats(qapp):
    spec = fonts.default_cjk()
    dlg = TextDialog(None, "添加文字", font_key=spec.key, size=16.0, default_wrap_width=260.0)
    assert dlg.wrap_cb.isChecked()
    assert abs(dlg.wrap_spin.value() - 260.0) < 0.1
    assert dlg.bold_btn.isEnabled() and dlg.italic_btn.isEnabled()

    # 模拟粘贴带 HTML、CRLF、单独 CR、Tab 和特殊符号的内容
    mime = QMimeData()
    mime.setHtml("<p><b>富文本</b></p>")
    mime.setText("第一行复制内容\r\n第二行\t带缩进\r第三行•符号✓")
    dlg.editor.insertFromMimeData(mime)

    dlg.bold_btn.setChecked(True)
    dlg.italic_btn.setChecked(True)
    dlg.underline_btn.setChecked(True)
    dlg.strikeout_btn.setChecked(True)
    dlg.align_btns["center"].click()
    dlg.line_height_spin.setValue(1.5)

    v = dlg.values()
    assert v["text"] == "第一行复制内容\n第二行    带缩进\n第三行•符号✓"
    assert v["bold"] and v["italic"] and v["underline"] and v["strikeout"]
    assert v["align"] == "center"
    assert abs(v["line_height"] - 1.5) < 0.01
    assert abs(v["wrap_width"] - 260.0) < 0.1
    dlg.close()


def test_annot_dialog_formatting_and_pdf_roundtrip(qapp):
    dlg = AnnotContentDialog(None, title="编辑批注内容", text="标题行\n要点一\n要点二")
    assert dlg.wrap_cb.isChecked()
    assert dlg.editor.lineWrapMode() == QTextEdit.WidgetWidth

    # 选中第一行设置粗体、斜体、下划线、删除线、居中、字号 18
    cur = dlg.editor.textCursor()
    cur.movePosition(QTextCursor.Start)
    cur.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
    dlg.editor.setTextCursor(cur)
    dlg.bold_btn.click()
    dlg.italic_btn.click()
    dlg.underline_btn.click()
    dlg.strikeout_btn.click()
    dlg.size_combo.setCurrentText("18")
    dlg.align_btns["center"].click()
    dlg.title_edit.setText("测试批注")

    # 切换自动换行
    dlg.wrap_cb.setChecked(False)
    assert dlg.editor.lineWrapMode() == QTextEdit.NoWrap
    dlg.wrap_cb.setChecked(True)
    assert dlg.editor.lineWrapMode() == QTextEdit.WidgetWidth

    v = dlg.values()
    assert v["text"] == "标题行\n要点一\n要点二"
    assert v["title"] == "测试批注"
    assert "font-weight" in v["html"] and "italic" in v["html"] and "underline" in v["html"]

    # 写入 PDF 便签后重新打开并载入编辑框，格式完整保留
    doc = fitz.open()
    page = doc.new_page(width=400, height=300)
    annots.add_note(page, fitz.Point(60, 60), v["text"], color=v["color"], html=v["html"], title=v["title"])
    doc2 = fitz.open(stream=doc.tobytes(), filetype="pdf")
    page2 = doc2[0]
    loaded = annots.get_annot_content(list(page2.annots())[0])

    dlg2 = AnnotContentDialog(None, text=loaded["text"], html=loaded["html"], annot_title=loaded["title"])
    cur2 = dlg2.editor.textCursor()
    cur2.setPosition(1)
    dlg2.editor.setTextCursor(cur2)
    assert dlg2.bold_btn.isChecked()
    assert dlg2.italic_btn.isChecked()
    assert dlg2.underline_btn.isChecked()
    assert dlg2.strikeout_btn.isChecked()
    assert dlg2.align_btns["center"].isChecked()
    assert dlg2.title_edit.text() == "测试批注"
    dlg.close()
    dlg2.close()


def test_textbox_controller_drag_reflow_and_undo(qapp):
    """在真实 PageView + TextBoxController 上模拟拖动右边中点缩窄/拉宽，验证自动换行与撤销。"""
    from app.document import PdfDocument
    from app.page_view import PageView
    from app.tools.base import ToolSettings
    from app.tools.text_tools import AddTextTool
    from app.ops import textbox

    class _Ctx:
        def __init__(self, doc, view):
            self.document = doc
            self.view = view
            self.settings = ToolSettings()
            self.messages = []

        def status(self, text: str) -> None:
            self.messages.append(text)

    raw = fitz.open()
    raw.new_page(width=400, height=300)
    pdf_doc = PdfDocument()
    pdf_doc.open_new(raw)
    view = PageView(pdf_doc)
    ctx = _Ctx(pdf_doc, view)
    tool = AddTextTool(ctx)
    view.set_tool(tool)

    text = "这是一段用于交互拖动测试的文字，拖动右边中点后应该自动换行并增加文本框高度。"
    spec = fonts.default_cjk()
    with pdf_doc.edit("添加文字", pages=[0], uses_fonts=True):
        xref = textbox.add_text_box(pdf_doc.page(0), fitz.Point(30, 30), text, spec,
                                    False, False, 14, (0, 0, 0), wrap_width=280)
    tool.boxes.select(0, xref)
    b_before = tool.boxes.selected()
    assert b_before is not None

    # 找到右边中点控制点（索引 5）并向左拖动缩窄 150pt
    handles = tool.boxes._pdf_handles(pdf_doc.page(0), b_before.rect)
    right_mid = handles[5]
    assert tool.boxes.handle_at(0, right_mid) == 5
    assert tool.boxes.press(0, right_mid)
    drag_to = fitz.Point(right_mid.x - 150, right_mid.y)
    assert tool.boxes.drag(0, drag_to)
    assert any("自动换行" in m for m in ctx.messages)
    assert tool.boxes.release(0, drag_to)

    b_after = tool.boxes.selected()
    assert b_after is not None
    assert b_after.rect.width < b_before.rect.width * 0.65
    assert b_after.rect.height > b_before.rect.height * 1.4
    assert abs(b_after.size - 14.0) < 0.05  # 字号保持不变

    # 撤销后恢复原宽度和高度
    pdf_doc.undo()
    b_undo = textbox.list_boxes(pdf_doc.page(0))[0]
    assert abs(b_undo.rect.width - b_before.rect.width) < 0.5
    view.close()


def test_theme_icons_and_main_window_smoke(qapp):
    """验证全局主题、矢量图标库和主窗口（欢迎页与文档视图）无报错渲染。"""
    from app.icons import get_icon
    from app.main_window import MainWindow
    from app.theme import apply_theme

    apply_theme(qapp)
    for name in ("open", "save", "undo", "redo", "zoom_in", "zoom_out", "sidebar",
                 "select", "hand", "highlight", "underline", "strikeout", "ink",
                 "rect", "ellipse", "arrow", "line", "note", "add_text", "edit_text",
                 "stamp", "rotate_left", "rotate_right", "prev", "next", "pdf_badge"):
        ic = get_icon(name)
        assert not ic.isNull(), name

    win = MainWindow()
    assert win.stack.currentIndex() == 0
    doc = fitz.open()
    doc.new_page(width=400, height=300)
    win.document.open_new(doc)
    assert win.stack.currentIndex() == 1
    win.document.close()
    win.close()


