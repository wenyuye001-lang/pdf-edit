import os

import fitz
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5.QtCore import QEventLoop, QTimer
from PyQt5.QtWidgets import QApplication, QDialog

from app import fonts
from app.document import PdfDocument
from app.ops import image_text, ocr, page_analysis, textbox
from app.dialogs import image_text_dialog


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def scan():
    doc = fitz.open()
    page = doc.new_page(width=400, height=120)
    with fitz.open() as source:
        src = source.new_page(width=400, height=120)
        src.insert_text((20, 55), "会议时间", fontname="china-s", fontsize=26)
        src.insert_text((155, 55), "2026", fontsize=26)
        page.insert_image(page.rect, pixmap=src.get_pixmap(dpi=300))
    return doc


@pytest.mark.parametrize("local", [False, True])
def test_real_reader(qapp, local):
    if not ocr.command()[0]:
        pytest.skip("Tesseract unavailable")
    doc = scan()
    page = doc[0]
    page.insert_text((25, 100), "NATIVE", fontsize=22)
    native, needed = page_analysis.analyze(page)
    assert needed and native[0].text == "NATIVE"
    reader = ocr.Reader(qapp)
    loop = QEventLoop()
    out = []
    def done(lines, err):
        out.extend((lines, err))
        loop.quit()
    reader.start(page, fitz.Rect(10, 22, 236, 65) if local else None, native, done)
    QTimer.singleShot(15000, loop.quit)
    loop.exec_()
    assert out and not out[1], out
    text = "".join(l.text for l in out[0])
    assert "会议时间" in text and "2026" in text and "NATIVE" not in text, text
    assert abs(out[0][0].bbox.x0 - 20) < 3
    assert not textbox.list_boxes(page)


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_hidden_and_rotation(qapp, rotation):
    model = PdfDocument()
    doc = scan()
    page = doc[0]
    page.insert_text((23, 55), "OLD", fontsize=22, render_mode=3)
    page.insert_text((25, 100), "KEEP", fontsize=16)
    page.set_rotation(rotation)
    model.open_new(doc)
    native, needed = page_analysis.analyze(page)
    assert needed and [s.text for s in native] == ["KEEP"]
    rect = fitz.Rect(18, 27, 219, 59)
    bg, ink = image_text.sample(page, rect)
    assert min(bg) > .96 and max(ink) < .1
    values = dict(text="NEW", spec=fonts.font_by_key("helv"), bold=False, italic=False,
                  size=12, color=ink)
    with model.edit("scan", pages=[0]):
        image_text.replace(page, rect, bg, values)
    with fitz.open(stream=doc.tobytes(), filetype="pdf") as saved:
        p = saved[0]
        assert "OLD" not in p.get_text() and "KEEP" in p.get_text()
        assert textbox.list_boxes(p)[0].text == "NEW"
        assert p.search_for("NEW")[0].intersects(rect)
        pix = p.get_pixmap(clip=rect*p.rotation_matrix)
        assert sum(b < 180 for b in pix.samples) < 900
    model.undo()
    assert "OLD" in model.page(0).get_text()
    model.redo()
    assert "NEW" in model.page(0).get_text()


def test_dialog_preview_and_delete(qapp, monkeypatch):
    doc = scan()
    page = doc[0]
    rect = fitz.Rect(18, 27, 219, 59)
    monkeypatch.setattr(QDialog, "exec_", lambda self: QDialog.Accepted)
    bg, v = image_text_dialog.edit_scan(None, page, rect, "", 0)
    assert not page.get_text()
    image_text.replace(page, rect, bg, v)
    assert min(page.get_pixmap(clip=rect).samples) == 255


def test_skewed_selection(qapp):
    from types import SimpleNamespace
    w, h = 403, 76
    raw = bytes(0 if abs(y-21-x*.08) < 7 and x % 16 < 10 else 255
                for y in range(h) for x in range(w))
    aligned = ocr.straighten_line(SimpleNamespace(samples=raw, width=w, height=h))
    assert len(aligned) == w*h
    assert sum(v < 120 for v in aligned[33*w:42*w]) > 1800


def test_scan_tool_roundtrip(qapp, monkeypatch, tmp_path):
    from app.main_window import MainWindow
    from app.dialogs.text_dialog import TextDialog
    from PyQt5.QtWidgets import QMessageBox

    window = MainWindow()
    original = tmp_path / "扫描件.pdf"
    scan().save(str(original))
    window.document.open(str(original))
    window.set_tool("edit_text")
    tool = window.tools["edit_text"]
    line = ocr.Line("会议时间", fitz.Rect(20, 33, 122, 58), 92)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: pytest.fail(str(args)))
    tool.timer.stop()
    with monkeypatch.context() as patch:
        patch.setattr(tool.reader, "start", lambda page, region, native, done: done([line], ""))
        tool._recognize()
    assert tool._green is not None and not window.document.modified
    def accept(self):
        if isinstance(self, TextDialog):
            self.editor.setText("会议日期修改")
        return QDialog.Accepted
    monkeypatch.setattr(QDialog, "exec_", accept)
    pt = fitz.Point(50, 45)
    tool.press(0, pt, None)
    tool.release(0, pt, None)
    assert not tool._lines
    file = tmp_path / "修改后.pdf"
    window.document.save(str(file))
    with fitz.open(str(file)) as saved:
        p = saved[0]
        assert p.search_for("会议日期修改")[0].x1 < 126
        assert textbox.list_boxes(p)[0].text == "会议日期修改"
    window.document.undo()
    assert not window.document.page(0).get_text()
    monkeypatch.setattr(ocr, "command", lambda region=False: (None, [], None))
    tool.press(0, fitz.Point(16, 29), None)
    tool.release(0, fitz.Point(126, 61), None)
    assert window.document.page(0).search_for("会议日期修改")
    window.set_tool("select")
    window.document.close()
    window.deleteLater()
