"""文字框（“添加文字”写的文字）：新建后能找到、移动、缩放、修改、删除。"""
from __future__ import annotations

import fitz
import pytest

from app import fonts
from app.ops import fontsubset, text_edit, textbox
from tests.test_ops import ink_bbox, make_doc


def blank_page(rotation=0):
    doc = fitz.open()
    page = doc.new_page(width=400, height=300)
    if rotation:
        page.set_rotation(rotation)
    return doc, doc[0]


def reopen(doc):
    return fitz.open(stream=doc.tobytes(), filetype="pdf")


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_add_box_upright_and_found(rotation):
    doc, page = blank_page(rotation)
    xref = textbox.add_text_box(page, fitz.Point(40, 40), "MMMMMMMMMM", fonts.font_by_key("helv"),
                                False, False, 20, (0, 0, 0))
    assert xref
    page = doc[0]
    boxes = textbox.list_boxes(page)
    assert [b.xref for b in boxes] == [xref]
    b = boxes[0]
    assert b.text == "MMMMMMMMMM" and abs(b.size - 20) < 1e-6
    x0, y0, x1, y1 = ink_bbox(page)
    assert abs(x0 - 40) < 6 and abs(y0 - 40) < 8
    assert (x1 - x0) > 3 * (y1 - y0)  # 正向水平显示
    disp = b.rect * page.rotation_matrix
    disp.normalize()
    assert disp.contains(fitz.Rect(x0 + 1, y0 + 1, x1 - 1, y1 - 1))  # 选中框把文字框住
    assert page.get_text("words")[0][4] == "MMMMMMMMMM"
    # 页面内容里只剩一句调用
    contents = b"".join(doc.xref_stream(x) for x in page.get_contents())
    assert b"BT" not in contents.split(b"Do")[-1]


@pytest.mark.parametrize("rotation", [0, 90])
def test_move_and_resize(rotation):
    doc, page = blank_page(rotation)
    textbox.add_text_box(page, fitz.Point(40, 40), "Hello", fonts.font_by_key("helv"), False, False, 20, (0, 0, 0))
    page = doc[0]
    b = textbox.list_boxes(page)[0]
    before = ink_bbox(page)
    textbox.move_box(page, b, 20, -20)
    b2 = textbox.list_boxes(page)[0]
    assert abs(b2.rect.x0 - b.rect.x0 - 20) < 0.01 and abs(b2.rect.y0 - b.rect.y0 + 20) < 0.01
    after = ink_bbox(page)
    shift = fitz.Point(20, -20) * page.rotation_matrix - fitz.Point(0, 0) * page.rotation_matrix
    assert abs(after[0] - before[0] - shift.x) <= 1 and abs(after[1] - before[1] - shift.y) <= 1
    # 放大一倍：字号跟着变，左上角不动
    r = b2.rect
    textbox.set_box_rect(page, b2, fitz.Rect(r.x0, r.y0, r.x0 + r.width * 2, r.y0 + r.height * 2))
    b3 = textbox.list_boxes(page)[0]
    assert abs(b3.size - 40) < 0.01
    assert abs(b3.rect.width - 2 * r.width) < 0.01 and abs(b3.rect.x0 - r.x0) < 0.01
    big = ink_bbox(page)
    assert (big[2] - big[0]) + (big[3] - big[1]) > 1.8 * ((after[2] - after[0]) + (after[3] - after[1]))
    # 字号有上下限
    textbox.set_box_rect(page, b3, fitz.Rect(r.x0, r.y0, r.x0 + 0.001, r.y0 + 0.001))
    assert textbox.list_boxes(page)[0].size >= textbox.MIN_SIZE - 1e-6


def test_delete_box_keeps_other_content():
    doc = make_doc(1)
    page = doc[0]
    textbox.add_text_box(page, fitz.Point(50, 230), "第一行\n第二行", fonts.default_cjk(), False, False,
                         14, (0, 0, 0))
    page = doc[0]
    assert "第一行" in page.get_text() and "第二行" in page.get_text()
    textbox.delete_box(page, textbox.list_boxes(page)[0])
    page = reopen(doc)[0]
    text = page.get_text()
    assert "第一行" not in text and "第二行" not in text
    assert "Hello World" in text and "Second line" in text
    assert textbox.list_boxes(page) == []


def test_replace_box_keeps_position():
    doc, page = blank_page()
    textbox.add_text_box(page, fitz.Point(60, 80), "old", fonts.font_by_key("helv"), False, False, 14, (0, 0, 0))
    page = doc[0]
    b = textbox.list_boxes(page)[0]
    textbox.move_box(page, b, 10, 10)
    b = textbox.list_boxes(page)[0]
    new = textbox.replace_box(page, b, "新的文字\nline 2", fonts.default_cjk(), False, False, 18, (1, 0, 0))
    page = doc[0]
    boxes = textbox.list_boxes(page)
    assert [x.xref for x in boxes] == [new]
    nb = boxes[0]
    assert nb.text == "新的文字\nline 2" and abs(nb.size - 18) < 1e-6 and nb.color == (1, 0, 0)
    pad_old, pad_new = 14 * 0.25, 18 * 0.25
    assert abs((nb.rect.x0 + pad_new) - (b.rect.x0 + pad_old)) < 0.01
    assert abs((nb.rect.y0 + pad_new) - (b.rect.y0 + pad_old)) < 0.01
    text = page.get_text()
    assert "old" not in text and "新的文字" in text


def test_boxes_survive_editing_other_text_save_and_page_copy():
    """修改页面上原有的文字（涂黑删除会重写页面内容）、保存、复制页面后，文字框还能找到。"""
    doc = make_doc(1)
    page = doc[0]
    textbox.add_text_box(page, fitz.Point(200, 20), "中文框", fonts.default_cjk(), False, False, 14, (0, 0, 0))
    page = doc[0]
    target = text_edit.span_at(text_edit.list_spans(page), fitz.Point(60, 95))
    spec, bold, italic = fonts.match_font(target.font, target.flags, "Changed")
    text_edit.replace_span(page, target, "Changed", spec, bold, italic, target.size, target.color)
    page = doc[0]
    boxes = textbox.list_boxes(page)
    assert len(boxes) == 1 and boxes[0].text == "中文框"
    textbox.move_box(page, boxes[0], 5, 5)
    textbox.delete_box(page, textbox.list_boxes(page)[0])
    assert "中文框" not in page.get_text() and "Changed" in page.get_text()

    textbox.add_text_box(page, fitz.Point(200, 20), "再加一个", fonts.default_cjk(), False, False, 14, (0, 0, 0))
    sub = fontsubset.subset_copy(doc.tobytes())
    assert sub is not None
    saved = fitz.open(stream=sub.tobytes(garbage=3, deflate=True), filetype="pdf")
    assert [b.text for b in textbox.list_boxes(saved[0])] == ["再加一个"]
    assert "再加一个" in saved[0].get_text()

    merged = fitz.open()
    merged.insert_pdf(saved)
    assert [b.text for b in textbox.list_boxes(merged[0])] == ["再加一个"]


def test_box_at_prefers_topmost():
    doc, page = blank_page()
    a = textbox.add_text_box(page, fitz.Point(50, 50), "AAAA", fonts.font_by_key("helv"), False, False, 20, (0, 0, 0))
    b = textbox.add_text_box(page, fitz.Point(55, 55), "BBBB", fonts.font_by_key("helv"), False, False, 20, (0, 0, 0))
    boxes = textbox.list_boxes(doc[0])
    assert textbox.box_at(boxes, fitz.Point(60, 62)).xref == b
    assert textbox.box_at(boxes, fitz.Point(300, 250)) is None
    assert {x.xref for x in boxes} == {a, b}
