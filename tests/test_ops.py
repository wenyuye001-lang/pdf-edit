"""ops/ 下纯 PDF 操作的测试。样本 PDF 都在测试里现场生成。"""
from __future__ import annotations

import io

import fitz
import pytest

from app import fonts
from app.ops import annots, fontsubset, pages, search, security, text_edit, watermark


def make_doc(n=5, rotation=0):
    doc = fitz.open()
    for i in range(n):
        p = doc.new_page(width=400, height=300)
        p.insert_text((50, 100), "Page %d Hello World" % (i + 1), fontsize=20)
        p.insert_text((50, 200), "Second line", fontsize=12, color=(1, 0, 0))
        if rotation:
            p.set_rotation(rotation)
    return fitz.open(stream=doc.tobytes(), filetype="pdf")


def page_texts(doc):
    return [doc[i].get_text().split("\n")[0] for i in range(doc.page_count)]


def ink_bbox(page, dark=128):
    """渲染页面，返回深色像素在显示坐标下的范围。"""
    pm = page.get_pixmap()
    xs, ys = [], []
    for y in range(pm.height):
        for x in range(pm.width):
            px = pm.pixel(x, y)
            if px[0] < dark and px[1] < dark and px[2] < dark:
                xs.append(x)
                ys.append(y)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


# ---------- 页码范围 ----------

def test_parse_ranges():
    assert pages.parse_ranges("", 5) == [0, 1, 2, 3, 4]
    assert pages.parse_ranges("1-2, 4", 5) == [0, 1, 3]
    assert pages.parse_ranges("4-", 5) == [3, 4]
    assert pages.parse_ranges("-2，5", 5) == [0, 1, 4]
    with pytest.raises(ValueError):
        pages.parse_ranges("6", 5)
    with pytest.raises(ValueError):
        pages.parse_ranges("abc", 5)
    assert pages.format_ranges([0, 1, 2, 4]) == "1-3,5"


# ---------- 页面管理 ----------

def test_rotate_delete_insert():
    doc = make_doc()
    pages.rotate_pages(doc, [0, 2], 90)
    assert [doc[i].rotation for i in range(5)] == [90, 0, 90, 0, 0]
    pages.delete_pages(doc, [1, 3])
    assert page_texts(doc) == ["Page 1 Hello World", "Page 3 Hello World", "Page 5 Hello World"]
    with pytest.raises(ValueError):
        pages.delete_pages(doc, [0, 1, 2])
    pages.insert_blank(doc, 1)
    assert doc.page_count == 4 and doc[1].get_text().strip() == ""
    pages.insert_blank(doc, doc.page_count)
    assert doc.page_count == 5


def test_move_pages():
    doc = make_doc()
    new = pages.move_pages(doc, [3, 4], 1)
    assert new == [1, 2]
    assert [t.split()[1] for t in page_texts(doc)] == ["1", "4", "5", "2", "3"]
    new = pages.move_pages(doc, [0], doc.page_count)
    assert new == [4]
    assert [t.split()[1] for t in page_texts(doc)] == ["4", "5", "2", "3", "1"]


def test_insert_pdf_extract_merge_split(tmp_path):
    doc = make_doc(3)
    other = make_doc(2)
    assert pages.insert_pdf(doc, other, 1) == 2
    assert [t.split()[1] for t in page_texts(doc)] == ["1", "1", "2", "2", "3"]

    ex = pages.extract(make_doc(5), [4, 0])
    assert [t.split()[1] for t in page_texts(ex)] == ["5", "1"]

    a, b = tmp_path / "a.pdf", tmp_path / "b.pdf"
    make_doc(2).save(str(a))
    make_doc(3).save(str(b))
    merged = pages.merge([str(a), str(b)])
    assert merged.page_count == 5

    groups = pages.split_groups(merged, "every", "2")
    assert groups == [[0, 1], [2, 3], [4]]
    assert pages.split_groups(merged, "ranges", "1-2; 3-") == [[0, 1], [2, 3, 4]]
    paths = pages.split(merged, groups, str(tmp_path), "out")
    assert [fitz.open(p).page_count for p in paths] == [2, 2, 1]


def test_insert_image_page(tmp_path):
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 20), False)
    pix.clear_with(200)
    path = tmp_path / "img.png"
    pix.save(str(path))
    doc = make_doc(1)
    pages.insert_image_page(doc, 1, str(path))
    assert doc.page_count == 2
    assert len(doc[1].get_images()) == 1


# ---------- 搜索 ----------

def test_search():
    doc = make_doc(3)
    hits = search.search(doc, "hello")
    assert [h[0] for h in hits] == [0, 1, 2]
    assert search.search(doc, "  ") == []


# ---------- 修改原有文字、添加文字 ----------

def test_replace_span_keeps_other_lines():
    doc = make_doc(1)
    page = doc[0]
    spans = text_edit.list_spans(page)
    target = text_edit.span_at(spans, fitz.Point(60, 95))
    assert target is not None and target.text.startswith("Page 1")
    spec, bold, italic = fonts.match_font(target.font, target.flags, "Changed")
    assert spec.kind == "base14"
    text_edit.replace_span(page, target, "Changed text", spec, bold, italic, target.size, target.color)
    text = page.get_text()
    assert "Changed text" in text
    assert "Hello World" not in text
    assert "Second line" in text  # 其他行不受影响
    new = [s for s in text_edit.list_spans(page) if s.text.startswith("Changed")][0]
    assert abs(new.size - target.size) < 0.01
    assert abs(new.origin.y - target.origin.y) < 0.5


def test_replace_span_chinese_and_delete():
    doc = make_doc(1)
    page = doc[0]
    target = text_edit.span_at(text_edit.list_spans(page), fitz.Point(60, 195))
    spec, bold, italic = fonts.match_font(target.font, target.flags, "中文内容")
    assert spec.is_cjk
    text_edit.replace_span(page, target, "中文内容", spec, bold, italic, 12, (0, 0, 1))
    assert "中文内容" in page.get_text()
    target = text_edit.span_at(text_edit.list_spans(page), fitz.Point(60, 95))
    text_edit.replace_span(page, target, "", spec, False, False, 12, (0, 0, 0))
    assert "Hello" not in page.get_text()


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_add_text_upright_on_rotated_page(rotation):
    doc = make_doc(1, rotation=rotation)
    page = doc[0]
    # 先清掉原有文字，便于判断新文字的位置
    text_edit.erase_text(page, [s.bbox for s in text_edit.list_spans(page)])
    spec = fonts.font_by_key("helv")
    text_edit.add_text(page, fitz.Point(40, 40), "MMMMMMMMMM", spec, False, False, 20, (0, 0, 0))
    box = ink_bbox(page)
    assert box is not None
    x0, y0, x1, y1 = box
    # 在显示坐标下：从 (40,40) 往右写，横向比纵向长（说明文字正向水平显示）
    assert abs(x0 - 40) < 6 and abs(y0 - 40) < 8
    assert (x1 - x0) > 3 * (y1 - y0)
    words = page.get_text("words")
    assert words and words[0][4] == "MMMMMMMMMM"


def test_add_text_multiline_chinese():
    doc = make_doc(1)
    page = doc[0]
    text_edit.add_text(page, fitz.Point(50, 230), "第一行\n第二行", fonts.default_cjk(), False, False,
                       14, (0, 0, 0))
    text = page.get_text()
    assert "第一行" in text and "第二行" in text


# ---------- 水印 ----------

@pytest.mark.parametrize("rotation", [0, 90])
def test_watermark(rotation):
    doc = make_doc(2, rotation=rotation)
    # 先清掉原有文字，便于判断水印位置
    text_edit.erase_text(doc[0], [s.bbox for s in text_edit.list_spans(doc[0])])
    watermark.add_text_watermark(doc, [0], "内部资料", fonts.default_cjk(), fontsize=40,
                                 color=(0, 0, 0), opacity=1.0, angle=0)
    assert "内部资料" in doc[0].get_text()
    assert "内部资料" not in doc[1].get_text()
    # angle=0 时，水印在显示坐标下应是水平的，并且大致居中
    x0, y0, x1, y1 = ink_bbox(doc[0])
    w, h = doc[0].rect.width, doc[0].rect.height
    assert (x1 - x0) > 2 * (y1 - y0)
    assert abs((x0 + x1) / 2 - w / 2) < 10 and abs((y0 + y1) / 2 - h / 2) < 15


def test_watermark_tiled():
    doc = make_doc(1)
    watermark.add_text_watermark(doc, [0], "机密", fonts.default_cjk(), fontsize=20, tiled=True)
    assert doc[0].get_text().count("机密") > 4


# ---------- 批注 ----------

def test_annotations():
    doc = make_doc(1)
    page = doc[0]
    words = page.get_text("words")
    sel = annots.words_between(words, fitz.Point(50, 90), fitz.Point(120, 90))
    assert annots.words_text(sel).startswith("Page 1")
    annots.add_markup(page, "highlight", annots.line_rects(sel), (1, 1, 0))
    annots.add_ink(page, [fitz.Point(10, 10), fitz.Point(30, 40), fitz.Point(60, 20)], (1, 0, 0), 2)
    annots.add_shape(page, "rect", fitz.Point(200, 200), fitz.Point(250, 260), (0, 0, 1), 1.5)
    annots.add_shape(page, "arrow", fitz.Point(300, 50), fitz.Point(350, 80), (0, 0, 1), 1.5)
    annots.add_note(page, fitz.Point(380, 20), "备注内容")
    kinds = sorted(a.type[1] for a in page.annots())
    assert kinds == ["Highlight", "Ink", "Line", "Square", "Text"]
    a = annots.annot_at(page, fitz.Point(220, 230))
    assert a is not None and a.type[1] == "Square"
    annots.set_annot_color(a, (0, 1, 0))
    data = doc.tobytes()
    re = fitz.open(stream=data, filetype="pdf")
    assert len(list(re[0].annots())) == 5


def test_annotation_rich_content_and_freetext_formatting():
    """批注与便签支持富文本（/RC）与样式持久化，FreeText 支持中文及字号/颜色/对齐更新。"""
    doc = make_doc(1)
    page = doc[0]
    html = '<html><body><p style="text-align:center;"><b>重点批注</b></p><p><span style="color:#ff0000;">第二行说明</span></p></body></html>'
    annots.add_note(page, fitz.Point(320, 40), "重点批注\n第二行说明", color=(0.2, 0.6, 1.0), html=html, title="审阅人")

    ft = page.add_freetext_annot(fitz.Rect(50, 120, 280, 210), "Initial", fontsize=12, text_color=(0, 0, 0))
    annots.set_annot_content(
        ft,
        text="中文文本框批注\n带格式",
        html="<html><body><p><b>中文文本框批注</b></p><p><i>带格式</i></p></body></html>",
        title="批注标题",
        color=(0.9, 0.1, 0.1),
        fill_color=(1.0, 1.0, 0.85),
        fontsize=16.0,
        align="center",
    )

    reopened = fitz.open(stream=doc.tobytes(), filetype="pdf")
    rpage = reopened[0]
    by_type = {a.type[1]: a for a in rpage.annots()}
    note_data = annots.get_annot_content(by_type["Text"])
    assert note_data["text"] == "重点批注\n第二行说明"
    assert note_data["title"] == "审阅人"
    assert "重点批注" in note_data["html"] and "#ff0000" in note_data["html"]

    ft_data = annots.get_annot_content(by_type["FreeText"])
    assert ft_data["text"] == "中文文本框批注\n带格式"
    assert ft_data["title"] == "批注标题"
    assert ft_data["is_freetext"] is True
    assert abs(ft_data["fontsize"] - 16.0) < 0.1
    assert ft_data["align"] == "center"
    assert "中文文本框批注" in ft_data["html"]
    # 验证 FreeText 中文已实际渲染出红色像素
    pm = rpage.get_pixmap()
    red_pixels = sum(1 for y in range(120, 210) for x in range(50, 280)
                     if pm.pixel(x, y)[0] > 180 and pm.pixel(x, y)[1] < 80)
    assert red_pixels > 50


def test_partial_chinese_line_highlight_and_selection():
    """中文无空格整行也能精确选中其中某几个字来高亮、下划线或复制，不再强制选中整行。"""
    doc = fitz.open()
    page = doc.new_page(width=400, height=300)
    spec = fonts.default_cjk()
    text_edit.add_text(page, fitz.Point(40, 60), "这是一段中文高亮测试文本\n第二行补充说明内容", spec, False, False, 14, (0, 0, 0))
    chars = annots.page_chars(page)
    assert len(chars) >= 20

    # 找到第一行里“高亮测试”四个字的精确坐标
    idx_start = next(i for i, c in enumerate(chars) if c[4] == "高")
    idx_end = next(i for i, c in enumerate(chars) if c[4] == "试")
    p_start = fitz.Point(chars[idx_start][0] + 1, (chars[idx_start][1] + chars[idx_start][3]) / 2)
    p_end = fitz.Point(chars[idx_end][2] - 1, (chars[idx_end][1] + chars[idx_end][3]) / 2)

    sel = annots.chars_between(chars, p_start, p_end)
    assert annots.chars_text(sel) == "高亮测试"
    # 反向拖动结果一致
    sel_rev = annots.chars_between(chars, p_end, p_start)
    assert annots.chars_text(sel_rev) == "高亮测试"

    rects = annots.line_rects(sel)
    assert len(rects) == 1
    full_line_w = chars[idx_end + 2][2] - chars[0][0]
    assert rects[0].width < full_line_w * 0.5  # 只高亮这几个字，而不是整行

    # 空白处拖动不误选文字
    assert annots.chars_between(chars, fitz.Point(340, 65), fitz.Point(380, 65)) == []

    # 跨行选部分文字：第一行末尾 + 第二行开头
    idx_l2 = next(i for i, c in enumerate(chars) if c[4] == "补")
    p_l2 = fitz.Point(chars[idx_l2][2] - 1, (chars[idx_l2][1] + chars[idx_l2][3]) / 2)
    multi = annots.chars_between(chars, p_start, p_l2)
    assert annots.chars_text(multi) == "高亮测试文本\n第二行补"
    assert len(annots.line_rects(multi)) == 2
    annots.add_markup(page, "highlight", rects, (1, 1, 0))
    assert len(list(page.annots())) == 1


@pytest.mark.parametrize("rotation", [0, 90, 270])
def test_insert_image_upright(rotation):
    # 左半黑、右半白的图片：放到页面后，显示坐标下深色部分应在左边
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 100, 50), False)
    pix.clear_with(255)
    for y in range(50):
        for x in range(50):
            pix.set_pixel(x, y, (0, 0, 0))
    data = pix.tobytes("png")
    doc = fitz.open()
    page = doc.new_page(width=400, height=300)
    page.set_rotation(rotation)
    annots.insert_image(page, fitz.Rect(100, 100, 200, 150), data)
    x0, y0, x1, y1 = ink_bbox(page)
    assert abs(x0 - 100) < 3 and abs(x1 - 150) < 3
    assert abs(y0 - 100) < 3 and abs(y1 - 150) < 3


# ---------- 加密 ----------

def test_encrypt_roundtrip(tmp_path):
    doc = make_doc(1)
    path = tmp_path / "enc.pdf"
    sec = security.Security(user_pw="123", owner_pw="456", allow_copy=False)
    doc.save(str(path), **security.save_kwargs(sec))
    enc = fitz.open(str(path))
    assert enc.needs_pass
    assert not enc.authenticate("wrong")
    assert enc.authenticate("123")
    assert "Hello" in enc[0].get_text()
    plain = tmp_path / "plain.pdf"
    enc.save(str(plain), **security.save_kwargs(None))
    assert not fitz.open(str(plain)).needs_pass


# ---------- 字体 ----------

def test_font_match():
    spec, bold, italic = fonts.match_font("ABCDEF+Times-BoldItalic", 0, "abc")
    assert spec.base14 == "tiro" and bold and italic
    spec, _, _ = fonts.match_font("SimSun", 0, "abc")
    assert spec.is_cjk
    spec, _, _ = fonts.match_font("FangSong_GB2312", 0, "abc")
    assert spec.is_cjk
    assert fonts.pick_font_for_text(fonts.font_by_key("helv"), "中文").is_cjk
    assert fonts.pick_font_for_text(fonts.font_by_key("helv"), "abc").base14 == "helv"


# ---------- 中文字体写入后能准确提取 ----------

def _cjk_specs():
    return [s for s in fonts.available_fonts() if s.kind != "base14"]


@pytest.mark.parametrize("spec", _cjk_specs())
def test_inserted_text_extracts_exactly(spec):
    """写入的文字复制、搜索出来要和原文完全一样（不能变成兼容汉字或不换行空格）。"""
    text = "第一行 关于开展检查的通知 AB 12"
    doc = fitz.open()
    page = doc.new_page()
    text_edit.add_text(page, fitz.Point(50, 50), text, spec, False, False, 14, (0, 0, 0))
    text_edit.add_text(page, fitz.Point(50, 100), "再写一行", spec, False, False, 14, (0, 0, 0))
    data = doc.tobytes()
    sub = fontsubset.subset_copy(data)
    assert sub is not None, "子集化失败：%s" % spec.label
    out = sub.tobytes(garbage=3, deflate=True)
    assert len(out) < 300 * 1024, (spec.label, len(out))  # 子集化后应该很小
    re2 = fitz.open(stream=out, filetype="pdf")
    got = re2[0].get_text().split("\n")
    assert got[0] == text, (spec.label, got)
    assert got[1] == "再写一行", (spec.label, got)
    assert re2[0].search_for("开展检查")


def test_find_font_by_name():
    names = {s.label for s in fonts.available_fonts()}
    if "黑体" in names:  # Windows 上有这些字体
        assert fonts.find_font_by_name("ABCDEF+SimHei").label == "黑体"
        assert fonts.find_font_by_name("FangSong_GB2312,Bold").label == "仿宋"
        assert fonts.match_font("KaiTi", 0, "abc")[0].label == "楷体"
    assert fonts.find_font_by_name("Helvetica") is None
    assert fonts.find_font_by_name("") is None
