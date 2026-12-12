"""批注和图片：高亮/下划线/删除线、画笔、形状、便签、图片签名。坐标都是未旋转的页面坐标。"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence, Tuple

import fitz

from app import fonts

MARKUP_KINDS = ("highlight", "underline", "strikeout", "squiggly")
SHAPE_KINDS = ("rect", "ellipse", "line", "arrow")

ANNOT_TYPE_NAMES = {
    "Highlight": "高亮", "Underline": "下划线", "StrikeOut": "删除线", "Squiggly": "波浪线",
    "Ink": "画笔", "Square": "矩形", "Circle": "椭圆", "Line": "直线/箭头",
    "Text": "便签", "FreeText": "文本框", "Stamp": "图章", "Polygon": "多边形",
    "PolyLine": "折线", "Caret": "插入符", "FileAttachment": "附件",
}


def page_chars(page: "fitz.Page") -> List[tuple]:
    """按阅读顺序提取页面上每个字符的位置，支持中英文按字精确选中、高亮和复制。

    返回列表元素为 (x0, y0, x1, y1, ch, block_no, line_no, char_no, dir_x, dir_y)。
    """
    chars: List[tuple] = []
    data = page.get_text("rawdict", flags=fitz.TEXT_PRESERVE_WHITESPACE)
    for bi, block in enumerate(data.get("blocks", [])):
        if block.get("type", 0) != 0:
            continue
        for li, line in enumerate(block.get("lines", [])):
            dx, dy = line.get("dir", (1.0, 0.0))
            ci = 0
            for span in line.get("spans", []):
                for ch in span.get("chars", []):
                    c = ch.get("c", "")
                    if not c or c in ("\r", "\n"):
                        continue
                    bbox = ch.get("bbox")
                    if not bbox or len(bbox) != 4:
                        continue
                    x0, y0, x1, y1 = float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
                    if x1 <= x0 and y1 <= y0:
                        continue
                    chars.append((x0, y0, x1, y1, c, bi, li, ci, float(dx), float(dy)))
                    ci += 1
    return chars


def chars_between(chars: Sequence[tuple], start: "fitz.Point", end: "fitz.Point") -> List[tuple]:
    """按光标中点位置精确选出 start 到 end 之间的字符片段（支持选单个字、行内几个字及跨行）。"""
    if not chars:
        return []

    def caret(pt: "fitz.Point") -> int:
        best_i, best_d = 0, None
        for i, ch in enumerate(chars):
            x0, y0, x1, y1 = ch[0], ch[1], ch[2], ch[3]
            dx = max(x0 - pt.x, 0.0, pt.x - x1)
            dy = max(y0 - pt.y, 0.0, pt.y - y1)
            # 沿文字垂直方向的距离权重大，优先锁定当前行
            dir_x = ch[8] if len(ch) > 9 else 1.0
            dir_y = ch[9] if len(ch) > 9 else 0.0
            if abs(dir_y) > abs(dir_x):
                d = dx * dx * 4.0 + dy * dy
            else:
                d = dx * dx + dy * dy * 4.0
            if best_d is None or d < best_d:
                best_i, best_d = i, d
        ch = chars[best_i]
        cx = (ch[0] + ch[2]) * 0.5
        cy = (ch[1] + ch[3]) * 0.5
        dir_x = ch[8] if len(ch) > 9 else 1.0
        dir_y = ch[9] if len(ch) > 9 else 0.0
        dot = (pt.x - cx) * dir_x + (pt.y - cy) * dir_y
        return best_i + 1 if dot > 0 else best_i

    a, b = caret(start), caret(end)
    if a == b:
        return []
    if a > b:
        a, b = b, a
    return list(chars[a:b])


def chars_text(chars: Sequence[tuple]) -> str:
    """把选中的字符序列还原为纯文本（同行直接拼接，跨行换行）。"""
    lines: List[List[str]] = []
    last = None
    for ch in chars:
        key = (ch[5], ch[6])
        if key != last:
            lines.append([])
            last = key
        lines[-1].append(ch[4])
    return "\n".join("".join(line) for line in lines)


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


def _encode_pdf_unicode(text: str) -> str:
    """编码为标准 PDF UTF-16BE 字符串，避免中文、引号、XML 尖括号转义问题。"""
    return "<FEFF" + text.encode("utf-16-be").hex() + ">"


def _extract_body_html(html: str) -> str:
    """从 Qt/HTML 文档中提取 <body>...</body> 作为 PDF 标准 /RC 富文本。"""
    if not html or not html.strip():
        return ""
    m = re.search(r"<body\b[^>]*>.*</body>", html, re.S | re.I)
    body = m.group(0) if m else "<body>%s</body>" % html
    if 'xmlns=' not in body[:120]:
        body = re.sub(r"<body\b", '<body xmlns="http://www.w3.org/1999/xhtml"', body, count=1, flags=re.I)
    return '<?xml version="1.0"?>' + body


def _parse_da(da: str) -> Tuple[float, Optional[tuple]]:
    """从 PDF FreeText 的 /DA 字符串解析字号和文字颜色。"""
    size = 12.0
    m = re.search(r"([\d.]+)\s+Tf", da or "")
    if m:
        try:
            v = float(m.group(1))
            if v > 0:
                size = v
        except ValueError:
            pass
    color = None
    m_rgb = re.search(r"([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+rg", da or "")
    if m_rgb:
        color = tuple(max(0.0, min(1.0, float(m_rgb.group(i)))) for i in (1, 2, 3))
    else:
        m_g = re.search(r"([\d.]+)\s+g\b", da or "")
        if m_g:
            g = max(0.0, min(1.0, float(m_g.group(1))))
            color = (g, g, g)
    return size, color


def add_note(page: "fitz.Page", point: "fitz.Point", text: str, color: tuple = (1, 0.85, 0),
             html: Optional[str] = None, title: Optional[str] = None, subject: Optional[str] = None):
    text = fonts.normalize_text(text)
    annot = page.add_text_annot(point, text, icon="Note")
    annot.set_colors(stroke=color)
    info = {"content": text}
    if title is not None:
        info["title"] = title
    if subject is not None:
        info["subject"] = subject
    annot.set_info(info)
    annot.update()
    if html:
        rc = _extract_body_html(html)
        if rc:
            page.parent.xref_set_key(annot.xref, "RC", _encode_pdf_unicode(rc))
    return annot


def get_annot_content(annot) -> Dict[str, object]:
    """读取批注的纯文本、富文本（/RC）及样式信息，供编辑框初始化使用。"""
    doc = annot.parent.parent
    info = annot.info or {}
    text = info.get("content", "") or ""
    kind, rc_val = doc.xref_get_key(annot.xref, "RC")
    html = ""
    if kind == "string" and rc_val:
        html = re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", rc_val, flags=re.I)
    colors = annot.colors or {}
    stroke = colors.get("stroke")
    fill = colors.get("fill")
    is_freetext = annot.type[1] == "FreeText"
    fontsize = 12.0
    text_color = (0.0, 0.0, 0.0)
    align = "left"
    if is_freetext:
        da_kind, da_val = doc.xref_get_key(annot.xref, "DA")
        if da_kind == "string" and da_val:
            fontsize, parsed_c = _parse_da(da_val)
            if parsed_c is not None:
                text_color = parsed_c
        q_kind, q_val = doc.xref_get_key(annot.xref, "Q")
        if q_kind == "int":
            align = {"0": "left", "1": "center", "2": "right"}.get(q_val.strip(), "left")
        # FreeText 在 MuPDF 里 stroke 往往存的是背景色（fill_color）
        annot_color = text_color
        fill_color = tuple(fill) if fill else (tuple(stroke) if stroke else None)
    else:
        annot_color = tuple(stroke) if stroke else (1.0, 0.85, 0.0)
        fill_color = tuple(fill) if fill else None
    return {
        "text": text,
        "html": html,
        "title": info.get("title", "") or "",
        "subject": info.get("subject", "") or "",
        "color": annot_color,
        "fill_color": fill_color,
        "fontsize": fontsize,
        "align": align,
        "is_freetext": is_freetext,
    }


def set_annot_content(annot, text: str, html: Optional[str] = None,
                      title: Optional[str] = None, subject: Optional[str] = None,
                      color: Optional[tuple] = None, fill_color: object = ...,
                      fontsize: Optional[float] = None, align: Optional[str] = None) -> None:
    """更新批注内容、富文本格式（/RC）及样式。"""
    doc = annot.parent.parent
    text = fonts.normalize_text(text)
    info = dict(annot.info or {})
    info["content"] = text
    if title is not None:
        info["title"] = title
    if subject is not None:
        info["subject"] = subject
    annot.set_info(info)

    if annot.type[1] == "FreeText":
        if align in ("left", "center", "right"):
            q_num = {"left": "0", "center": "1", "right": "2"}[align]
            doc.xref_set_key(annot.xref, "Q", q_num)
        kwargs: Dict[str, object] = {}
        if fontsize is not None and fontsize > 0:
            kwargs["fontsize"] = float(fontsize)
        if color is not None:
            kwargs["text_color"] = tuple(color)
        if fill_color is not ...:
            kwargs["fill_color"] = tuple(fill_color) if fill_color is not None else None
        kwargs["fontname"] = "china-s" if fonts.needs_cjk(text) else "helv"
        annot.update(**kwargs)
    else:
        if color is not None:
            set_annot_color(annot, color)
        else:
            annot.update()

    if html is not None:
        rc = _extract_body_html(html)
        if rc:
            doc.xref_set_key(annot.xref, "RC", _encode_pdf_unicode(rc))
        else:
            doc.xref_set_key(annot.xref, "RC", "null")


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
