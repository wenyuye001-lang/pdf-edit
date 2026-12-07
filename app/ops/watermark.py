"""文字水印。"""
from __future__ import annotations

from typing import Sequence

import fitz

from app import fonts


def add_text_watermark(doc: "fitz.Document", pages: Sequence[int], text: str, spec: "fonts.FontSpec",
                       fontsize: float = 48, color: tuple = (0.6, 0.6, 0.6), opacity: float = 0.3,
                       angle: float = 45, tiled: bool = False) -> None:
    """给指定页面加文字水印。angle 是界面上看到的逆时针角度；tiled 为 True 时铺满整页。"""
    text = text.strip()
    if not text:
        raise ValueError("水印文字不能为空")
    spec = fonts.pick_font_for_text(spec, text)
    font = fonts.measure_font(spec)
    width = font.text_length(text, fontsize=fontsize)
    for pno in pages:
        page = doc[pno]
        area = page.rect * page.derotation_matrix  # 未旋转坐标下的整页范围
        eff_angle = angle + page.rotation
        if tiled:
            step_x = width + fontsize * 3
            step_y = fontsize * 5
            centers = []
            y = area.y0 - step_y
            row = 0
            while y < area.y1 + step_y:
                x = area.x0 - step_x + (step_x / 2 if row % 2 else 0)
                while x < area.x1 + step_x:
                    centers.append(fitz.Point(x, y))
                    x += step_x
                y += step_y
                row += 1
        else:
            centers = [fitz.Point((area.x0 + area.x1) / 2, (area.y0 + area.y1) / 2)]
        for c in centers:
            start = fitz.Point(c.x - width / 2, c.y + fontsize * 0.35)
            fonts.insert_text(page, start, text, spec, fontsize=fontsize, color=color,
                              fill_opacity=opacity, stroke_opacity=opacity,
                              morph=(c, fitz.Matrix(eff_angle)), overlay=True)
