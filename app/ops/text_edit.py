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
    new_text = fonts.normalize_text(new_text).replace("\n", " ")
    if not new_text.strip():
        return
    spec = fonts.pick_font_for_text(spec, new_text)
    dx, dy = span.direction
    x_offset = 0.0
    for run_text, run_spec in fonts.split_font_runs(new_text, spec, bold, italic):
        pt = fitz.Point(span.origin.x + dx * x_offset, span.origin.y + dy * x_offset)
        morph = None
        if not span.horizontal:
            mat = fitz.Matrix(_direction_angle(span.direction))
            if run_spec.kind != "base14" and italic:
                mat = fitz.Matrix(1, 0, 0.22, 1, 0, 0) * mat
            morph = (pt, mat)
        fonts.insert_styled_run(page, pt, run_text, run_spec, bold, italic,
                                fontsize=size, color=color, morph=morph)
        x_offset += fonts.measure_font(run_spec, bold, italic).text_length(run_text, fontsize=size)


def text_lines_size(text: str, spec: "fonts.FontSpec", bold: bool, italic: bool, size: float,
                    line_height: float = 1.3):
    """多行文字的显示宽度和高度（点）。"""
    text = fonts.normalize_text(text)
    lines = text.split("\n")
    width = max((fonts.measure_text_width(line, spec, bold, italic, size) for line in lines), default=0.0)
    return width, size * line_height * len(lines)


def add_text(page: "fitz.Page", display_top_left: "fitz.Point", text: str, spec: "fonts.FontSpec",
             bold: bool, italic: bool, size: float, color: tuple, line_height: float = 1.3,
             align: str = "left", underline: bool = False, strikeout: bool = False,
             box_width: Optional[float] = None, lines: Optional[Sequence[str]] = None) -> None:
    """在页面上写入新文字。display_top_left 是界面上（旋转后）文字左上角的位置，文字始终正向显示。"""
    if lines is None:
        text = fonts.normalize_text(text)
        if not text.strip():
            return
        draw_lines = text.split("\n")
    else:
        draw_lines = list(lines)
        if not any(line.strip() for line in draw_lines):
            return
    spec = fonts.pick_font_for_text(spec, "\n".join(draw_lines))
    font = fonts.measure_font(spec, bold, italic)
    ascender = font.ascender if font.ascender > 0 else 0.9
    derot = page.derotation_matrix
    widths = [fonts.measure_text_width(line, spec, bold, italic, size) for line in draw_lines]
    content_w = float(box_width) if box_width and box_width > 0 else max(widths, default=0.0)
    rule_w = max(0.6, size * 0.06)

    for i, (line, lw) in enumerate(zip(draw_lines, widths)):
        if not line:
            continue
        if align == "center":
            x_start = display_top_left.x + max(0.0, (content_w - lw) / 2.0)
        elif align == "right":
            x_start = display_top_left.x + max(0.0, content_w - lw)
        else:
            x_start = display_top_left.x
        base_y = display_top_left.y + size * ascender + i * size * line_height
        x_cur = x_start
        for run_text, run_spec in fonts.split_font_runs(line, spec, bold, italic):
            disp = fitz.Point(x_cur, base_y)
            fonts.insert_styled_run(page, disp * derot, run_text, run_spec, bold, italic,
                                    fontsize=size, color=color, rotate=page.rotation)
            x_cur += fonts.measure_font(run_spec, bold, italic).text_length(run_text, fontsize=size)
        if underline and line.strip():
            uy = base_y + size * 0.14
            page.draw_line(fitz.Point(x_start, uy) * derot, fitz.Point(x_start + lw, uy) * derot,
                           color=color, width=rule_w)
        if strikeout and line.strip():
            sy = base_y - size * 0.30
            page.draw_line(fitz.Point(x_start, sy) * derot, fitz.Point(x_start + lw, sy) * derot,
                           color=color, width=rule_w)
