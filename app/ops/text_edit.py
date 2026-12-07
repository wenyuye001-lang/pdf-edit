"""文字操作：列出页面上的文字片段、修改原有文字、添加新文字。

坐标约定：get_text、insert_text、批注都使用“未旋转”的页面坐标；
界面上看到的是旋转后的页面，两者用 page.rotation_matrix / page.derotation_matrix 换算。
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence

import fitz

from app import fonts


class Span:
    """页面上的一段文字（同一字体、字号、颜色）。"""

    def __init__(self, text: str, bbox: "fitz.Rect", origin: "fitz.Point", size: float,
                 font: str, flags: int, color: tuple, direction: tuple):
        self.text = text
        self.bbox = bbox
        self.origin = origin
        self.size = size
        self.font = font
        self.flags = flags
        self.color = color
        self.direction = direction

    @property
    def horizontal(self) -> bool:
        return abs(self.direction[1]) < 1e-3 and self.direction[0] > 0


def list_spans(page: "fitz.Page") -> List[Span]:
    spans: List[Span] = []
    data = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)
    for block in data.get("blocks", []):
        if block.get("type", 0) != 0:
            continue
        for line in block.get("lines", []):
            d = tuple(line.get("dir", (1, 0)))
            for s in line.get("spans", []):
                text = s.get("text", "")
                if not text.strip():
                    continue
                spans.append(Span(
                    text=text,
                    bbox=fitz.Rect(s["bbox"]),
                    origin=fitz.Point(s["origin"]),
                    size=float(s.get("size", 12)),
                    font=s.get("font", ""),
                    flags=int(s.get("flags", 0)),
                    color=fitz.sRGB_to_pdf(int(s.get("color", 0))),
                    direction=d,
                ))
    return spans


def span_at(spans: Sequence[Span], point: "fitz.Point", tolerance: float = 2.0) -> Optional[Span]:
    """找到包含该点的文字片段，有多个时取面积最小的。"""
    best = None
    best_area = None
    for s in spans:
        r = fitz.Rect(s.bbox)
        r.x0 -= tolerance
        r.y0 -= tolerance
        r.x1 += tolerance
        r.y1 += tolerance
        if r.contains(point):
            area = abs(s.bbox.width * s.bbox.height)
            if best is None or area < best_area:
                best, best_area = s, area
    return best


def apply_redactions(page: "fitz.Page") -> None:
    """执行涂黑删除，只删文字，保留图片和线条。兼容旧版 PyMuPDF。"""
    kwargs = {"images": fitz.PDF_REDACT_IMAGE_NONE}
    if hasattr(fitz, "PDF_REDACT_LINE_ART_NONE"):
        kwargs["graphics"] = fitz.PDF_REDACT_LINE_ART_NONE
    try:
        page.apply_redactions(**kwargs)
    except TypeError:
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE)


def erase_text(page: "fitz.Page", rects: Sequence["fitz.Rect"]) -> None:
    """删除这些区域里的文字。区域四周略微收缩，避免误删相邻行和相邻文字。"""
    for r in rects:
        r = fitz.Rect(r)
        h = r.height
        w = r.width
        shrink_y = h * 0.2
        shrink_x = min(1.0, w * 0.05)
        inner = fitz.Rect(r.x0 + shrink_x, r.y0 + shrink_y, r.x1 - shrink_x, r.y1 - shrink_y)
        if inner.is_empty:
            inner = r
        page.add_redact_annot(inner, fill=False)
    apply_redactions(page)


def _direction_angle(direction: tuple) -> float:
    """文字方向向量（y 轴向下）转成逆时针角度（度）。"""
    return math.degrees(math.atan2(-direction[1], direction[0]))


def replace_span(page: "fitz.Page", span: Span, new_text: str, spec: "fonts.FontSpec",
                 bold: bool, italic: bool, size: float, color: tuple) -> None:
    """把一段原有文字替换成新文字（new_text 为空表示删除）。"""
    erase_text(page, [span.bbox])
    new_text = new_text.replace("\r", "").replace("\n", " ")
    if not new_text.strip():
        return
    spec = fonts.pick_font_for_text(spec, new_text)
    kwargs = dict(fontsize=size, color=color)
    if not span.horizontal:
        kwargs["morph"] = (span.origin, fitz.Matrix(_direction_angle(span.direction)))
    fonts.insert_text(page, span.origin, new_text, spec, bold, italic, **kwargs)


def text_lines_size(text: str, spec: "fonts.FontSpec", bold: bool, italic: bool, size: float,
                    line_height: float = 1.3):
    """多行文字的显示宽度和高度（点）。"""
    font = fonts.measure_font(spec, bold, italic)
    lines = text.split("\n")
    width = max((font.text_length(line, fontsize=size) for line in lines), default=0)
    return width, size * line_height * len(lines)


def add_text(page: "fitz.Page", display_top_left: "fitz.Point", text: str, spec: "fonts.FontSpec",
             bold: bool, italic: bool, size: float, color: tuple, line_height: float = 1.3) -> None:
    """在页面上写入新文字。display_top_left 是界面上（旋转后）文字左上角的位置，文字始终正向显示。"""
    text = text.replace("\r", "")
    if not text.strip():
        return
    spec = fonts.pick_font_for_text(spec, text)
    font = fonts.measure_font(spec, bold, italic)
    ascender = font.ascender if font.ascender > 0 else 0.9
    derot = page.derotation_matrix
    for i, line in enumerate(text.split("\n")):
        if not line:
            continue
        disp = fitz.Point(display_top_left.x, display_top_left.y + size * ascender + i * size * line_height)
        fonts.insert_text(page, disp * derot, line, spec, bold, italic, fontsize=size, color=color,
                          rotate=page.rotation)
