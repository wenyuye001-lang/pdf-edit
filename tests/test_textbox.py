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


def test_pasted_text_normalization_wrap_and_glyph_fallback():
    """粘贴含长段落、\r\n、单独 \r、\t、特殊符号（• ✓ →）和不可见字符的文本时，自动换行且不丢任何字。"""
    doc, page = blank_page()
    spec = fonts.default_cjk()
    raw = (
        "第一段：这是一段很长很长很长很长很长很长很长很长的复制过来的文字，包含English123。\r\n"
        "第二段\t带制表符\r"
        "第三段\u00a0•项目符号\u200b ✓检查通过 →完成"
    )
    xref = textbox.add_text_box(page, fitz.Point(30, 30), raw, spec, False, False, 14, (0, 0, 0), wrap_width=240)
    assert xref
    b = textbox.list_boxes(doc[0])[0]
    assert b.rect.x1 <= 300  # 自动换行后完整落在页面内，不超出右边
    extracted = doc[0].get_text()
    assert "\x00" not in extracted
    for piece in ("第一段", "English123", "第二段", "带制表符", "第三段", "•", "✓", "检查通过", "→", "完成"):
        assert piece in extracted, (piece, extracted)
    # 字体子集化后文字仍完整一致
    sub = fontsubset.subset_copy(doc.tobytes())
    assert sub is not None
    sub_text = sub[0].get_text()
    for piece in ("第一段", "English123", "•", "✓", "→", "完成"):
        assert piece in sub_text


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_reflow_box_wraps_and_unwraps_on_all_rotations(rotation):
    """调整文字框宽度后自动重新换行：变窄行数增加、高度变大；变宽行数减少、高度变小。"""
    doc, page = blank_page(rotation)
    text = "这是一段用于测试自动换行功能的中文段落，包含 English words 和数字 2026。"
    spec = fonts.default_cjk()
    textbox.add_text_box(page, fitz.Point(20, 20), text, spec, True, True, 14, (0.1, 0.2, 0.8),
                         line_height=1.5, align="center", underline=True, strikeout=True, wrap_width=240)
    page = doc[0]
    b1 = textbox.list_boxes(page)[0]
    d1 = textbox.box_display_rect(page, b1)
    assert b1.bold and b1.italic and b1.underline and b1.strikeout
    assert b1.align == "center" and abs(b1.line_height - 1.5) < 1e-6
    assert abs(b1.wrap_width - 240) < 0.1

    # 变窄到 100pt：自动换行增多，高度显著增加，字号和样式不变
    tl = textbox.box_display_top_left(page, b1)
    xref2 = textbox.reflow_box(page, b1, tl, 100)
    assert xref2
    page = doc[0]
    b2 = textbox.list_boxes(page)[0]
    d2 = textbox.box_display_rect(page, b2)
    assert d2.width < d1.width * 0.65
    assert d2.height > d1.height * 1.4
    assert abs(b2.size - 14) < 1e-6
    assert b2.bold and b2.italic and b2.underline and b2.strikeout and b2.align == "center"
    extracted = page.get_text().replace("\n", "")
    assert "自动换行功能" in extracted and "2026" in extracted

    # 再拉宽到 260pt：重新展开，高度变回较矮
    xref3 = textbox.reflow_box(page, b2, textbox.box_display_top_left(page, b2), 260)
    assert xref3
    b3 = textbox.list_boxes(doc[0])[0]
    d3 = textbox.box_display_rect(doc[0], b3)
    assert d3.width > d2.width * 1.8
    assert d3.height < d2.height * 0.7


def test_wrap_text_edge_cases():
    spec = fonts.default_cjk()
    # 保留空行与长英文词拆分，不丢字符
    text = "First paragraph\n\nSupercalifragilisticexpialidocious 中文测试"
    lines = textbox.wrap_text(text, spec, False, False, 14, 90)
    assert "" in lines  # 空行被保留
    assert len(lines) >= 4
    joined = "".join(lines).replace(" ", "")
    assert joined == text.replace("\n", "").replace(" ", "")

