"""批注和图片：高亮/下划线/删除线、画笔、形状、便签、图片签名。坐标都是未旋转的页面坐标。"""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

import fitz

MARKUP_KINDS = ("highlight", "underline", "strikeout", "squiggly")
SHAPE_KINDS = ("rect", "ellipse", "line", "arrow")

ANNOT_TYPE_NAMES = {
    "Highlight": "高亮", "Underline": "下划线", "StrikeOut": "删除线", "Squiggly": "波浪线",
    "Ink": "画笔", "Square": "矩形", "Circle": "椭圆", "Line": "直线/箭头",
    "Text": "便签", "FreeText": "文本框", "Stamp": "图章", "Polygon": "多边形",
    "PolyLine": "折线", "Caret": "插入符", "FileAttachment": "附件",
}


def words_between(words: Sequence[tuple], start: "fitz.Point", end: "fitz.Point") -> List[tuple]:
    """按阅读顺序选出 start 到 end 之间的单词（words 是 page.get_text("words") 的结果）。"""
    if not words:
        return []

    def nearest(pt):
        best_i, best_d = 0, None
        for i, w in enumerate(words):
            r = fitz.Rect(w[:4])
            dx = max(r.x0 - pt.x, 0, pt.x - r.x1)
            dy = max(r.y0 - pt.y, 0, pt.y - r.y1)
            d = dx * dx + dy * dy * 4  # 纵向距离权重大一点，优先同一行
            if best_d is None or d < best_d:
                best_i, best_d = i, d
        return best_i

    a, b = nearest(start), nearest(end)
    if a > b:
        a, b = b, a
    return list(words[a:b + 1])


def line_rects(words: Sequence[tuple]) -> List["fitz.Rect"]:
    """把同一行的单词合并成一个矩形。"""
    groups = {}
    order = []
    for w in words:
        key = (w[5], w[6])  # block_no, line_no
        if key not in groups:
            groups[key] = fitz.Rect(w[:4])
            order.append(key)
        else:
            groups[key] |= fitz.Rect(w[:4])
    return [groups[k] for k in order]


def words_text(words: Sequence[tuple]) -> str:
    lines = []
    last = None
    for w in words:
        key = (w[5], w[6])
        if key != last:
            lines.append([])
            last = key
        lines[-1].append(w[4])
    return "\n".join(" ".join(l) for l in lines)


def add_markup(page: "fitz.Page", kind: str, rects: Sequence["fitz.Rect"], color: tuple):
    quads = [fitz.Rect(r).quad for r in rects]
    if kind == "highlight":
        annot = page.add_highlight_annot(quads)
    elif kind == "underline":
        annot = page.add_underline_annot(quads)
    elif kind == "strikeout":
        annot = page.add_strikeout_annot(quads)
    elif kind == "squiggly":
        annot = page.add_squiggly_annot(quads)
    else:
        raise ValueError(kind)
    annot.set_colors(stroke=color)
    annot.update()
    return annot


def add_ink(page: "fitz.Page", points: Sequence["fitz.Point"], color: tuple, width: float):
    annot = page.add_ink_annot([[(p.x, p.y) for p in points]])
    annot.set_colors(stroke=color)
    annot.set_border(width=width)
    annot.update()
    return annot


def add_shape(page: "fitz.Page", kind: str, p1: "fitz.Point", p2: "fitz.Point", color: tuple,
              width: float, fill: Optional[tuple] = None):
    if kind in ("rect", "ellipse"):
        r = fitz.Rect(p1, p2)
        r.normalize()
        annot = page.add_rect_annot(r) if kind == "rect" else page.add_circle_annot(r)
        annot.set_colors(stroke=color, fill=fill)
    else:
        annot = page.add_line_annot(p1, p2)
        annot.set_colors(stroke=color, fill=color)
        if kind == "arrow":
            annot.set_line_ends(fitz.PDF_ANNOT_LE_NONE, fitz.PDF_ANNOT_LE_CLOSED_ARROW)
    annot.set_border(width=width)
    annot.update()
    return annot


def add_note(page: "fitz.Page", point: "fitz.Point", text: str, color: tuple = (1, 0.85, 0)):
    annot = page.add_text_annot(point, text, icon="Note")
    annot.set_colors(stroke=color)
    annot.set_info(content=text)
    annot.update()
    return annot


def annot_at(page: "fitz.Page", point: "fitz.Point"):
    """点击位置下的批注（多个时取面积最小的），没有返回 None。"""
    best = None
    best_area = None
    for annot in page.annots():
        r = annot.rect
        if r.contains(point):
            area = abs(r.width * r.height)
            if best is None or area < best_area:
                best, best_area = annot, area
    return best


def find_annot(page: "fitz.Page", xref: int):
    for annot in page.annots():
        if annot.xref == xref:
            return annot
    return None


def annot_kind(annot) -> str:
    name = annot.type[1]
    return ANNOT_TYPE_NAMES.get(name, name)


def set_annot_color(annot, color: tuple) -> None:
    if annot.type[1] in ("Square", "Circle"):
        fill = annot.colors.get("fill")
        annot.set_colors(stroke=color, fill=fill if fill else None)
    elif annot.type[1] == "Line":
        annot.set_colors(stroke=color, fill=color)
    else:
        annot.set_colors(stroke=color)
    annot.update()


def insert_image(page: "fitz.Page", display_rect: "fitz.Rect", image: bytes) -> None:
    """在界面上框选的位置放一张图片（签名、印章），图片始终正向显示。"""
    rect = fitz.Rect(display_rect) * page.derotation_matrix
    rect.normalize()
    page.insert_image(rect, stream=image, keep_proportion=True, rotate=page.rotation, overlay=True)


def image_size(image: bytes) -> Tuple[int, int]:
    pix = fitz.Pixmap(image)
    return pix.width, pix.height
