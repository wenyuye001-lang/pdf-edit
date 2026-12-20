"""Visual replacement on a scan. The original pixels are not securely erased."""
from __future__ import annotations

from collections import Counter

import fitz

from app import fonts
from app.ops import page_analysis, text_edit, textbox


def sample(page, rect):
    """Estimate the paper tone from the perimeter and the ink from high contrast pixels."""
    display = rect * page.rotation_matrix
    scale = min(3, 700 / max(display.width, display.height))
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=display, annots=False)
    w, h = pix.width, pix.height
    pixels = pix.samples
    edge = Counter()
    colors = Counter()
    for y in range(h):
        for x in range(w):
            offset = (y*w+x)*3
            rgb = tuple(pixels[offset:offset+3])
            colors[rgb] += 1
            if y in (0, h-1) or x in (0, w-1):
                edge[rgb] += 1
    bg = edge.most_common(1)[0][0]
    def distance(c):
        return sum(abs(a-b) for a, b in zip(c, bg))
    ink = max(colors, key=lambda c: distance(c) * colors[c] ** .15)
    if distance(ink) < 60:
        ink = (0, 0, 0) if sum(bg) > 380 else (255, 255, 255)
    return tuple(v/255 for v in bg), tuple(v/255 for v in ink)


def guess_size(display, text, spec):
    size = display.height * (1.08 if fonts.needs_cjk(text) else 1.28)
    width = fonts.measure_text_width(text, spec, size=1)
    if width > 0:
        size = max(size * .75, min(size * 1.2, display.width / width))
    return round(max(4, min(400, size)), 1)


def replace(page, rect, background, values):
    display = rect * page.rotation_matrix
    if any(r.intersects(rect) for r in page_analysis.hidden_rects(page)):
        if page.first_annot and any(a.type[0] == fitz.PDF_ANNOT_REDACT for a in page.annots()):
            raise ValueError("页面有尚未应用的涂黑标记，无法安全清除隐藏文字。")
        text_edit.erase_text(page, [rect])
    page.draw_rect(rect, color=None, fill=background, overlay=True)
    if not values["text"].strip():
        return
    v = values
    spec = fonts.pick_font_for_text(v["spec"], v["text"])
    font = fonts.measure_font(spec, v["bold"], v["italic"])
    size = v["size"]
    # Align the estimated ink centre, accounting for the font's baseline offset.
    baseline = (display.y0 + display.y1) / 2 + size * (.34 if fonts.needs_cjk(v["text"]) else .33)
    point = fitz.Point(display.x0, baseline - size * font.ascender)
    if not textbox.add_text_box(page, point, **v):
        raise ValueError("无法写入新文字。")
