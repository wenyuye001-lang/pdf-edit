"""文字框：用“添加文字”写上去的文字，写完以后还能选中、移动、缩放、修改和删除。

每个文字框是页面上的一个表单对象（Form XObject）：
- 对象里是写好的文字（和直接写进页面的内容完全一样，用的字体也是页面上的字体）；
- 对象字典的 /Matrix 决定它在页面上的位置和大小，所以移动、缩放只改这一个值，不动文字本身；
- 对象字典里的 /PEText 记着原始文字、字体、字号、颜色，用来再次修改。
页面内容里只有一句 “/PETx0 Do”，删除文字框就是去掉这一句。
修改页面上其他文字时，MuPDF 会重写页面内容、复制表单对象并改名，/PEText 跟着保留，所以按它识别。
别的阅读器把它当作普通文字显示，可以复制、搜索。

坐标：对外都用未旋转的页面坐标（和 get_text、批注一样）。
"""
from __future__ import annotations

import json
import re
from typing import List, Optional, Sequence

import fitz

from app import fonts
from app.ops import text_edit

META_KEY = "PEText"
NAME_PREFIX = "PETx"
LINE_HEIGHT = 1.3
MIN_SIZE = 2.0
MAX_SIZE = 400.0


class TextBox:
    """页面上的一个文字框。rect 是它在页面上占的区域（未旋转坐标），size 是实际显示的字号。"""

    def __init__(self, xref: int, name: str, rect: "fitz.Rect", matrix: "fitz.Matrix",
                 bbox: "fitz.Rect", meta: dict):
        self.xref = xref
        self.name = name
        self.rect = rect
        self.matrix = matrix
        self.bbox = bbox
        self.meta = meta

    @property
    def text(self) -> str:
        return self.meta.get("text", "")

    @property
    def scale(self) -> float:
        m = self.matrix
        return abs(m.a * m.d - m.b * m.c) ** 0.5 or 1.0

    @property
    def size(self) -> float:
        return float(self.meta.get("size", 12)) * self.scale

    @property
    def color(self) -> tuple:
        return tuple(self.meta.get("color", (0, 0, 0)))

    @property
    def bold(self) -> bool:
        return bool(self.meta.get("bold"))

    @property
    def italic(self) -> bool:
        return bool(self.meta.get("italic"))

    @property
    def font_key(self) -> str:
        return self.meta.get("font", "helv")

    def __repr__(self) -> str:  # pragma: no cover
        return "TextBox(%s, %r, %s)" % (self.name, self.text, self.rect)


# ---------- 读写 PDF 字典的小工具 ----------

def _floats(value: str) -> List[float]:
    return [float(v) for v in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)", value)]


def _get_array(doc, xref: int, key: str) -> Optional[List[float]]:
    kind, value = doc.xref_get_key(xref, key)
    if kind != "array":
        return None
    return _floats(value)


def _fmt(v: float) -> str:
    s = "%.4f" % v
    s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _array(values: Sequence[float]) -> str:
    return "[" + " ".join(_fmt(v) for v in values) + "]"


def _encode_meta(meta: dict) -> str:
    data = json.dumps(meta, ensure_ascii=True, separators=(",", ":"))
    return "<" + data.encode("ascii").hex() + ">"


def _decode_meta(doc, xref: int) -> Optional[dict]:
    kind, value = doc.xref_get_key(xref, META_KEY)
    if kind != "string" or not value:
        return None
    try:
        meta = json.loads(value)
    except ValueError:
        return None
    return meta if isinstance(meta, dict) and "text" in meta else None


def _resources_target(doc, page: "fitz.Page"):
    """返回 (对象编号, 键前缀)，用于读写页面资源里的 XObject 字典。"""
    kind, value = doc.xref_get_key(page.xref, "Resources")
    if kind == "xref":
        return int(value.split()[0]), ""
    return page.xref, "Resources/"


def _xobject_names(doc, page: "fitz.Page") -> dict:
    """页面资源里的 XObject：名字 -> 对象编号。"""
    target, prefix = _resources_target(doc, page)
    kind, value = doc.xref_get_key(target, prefix + "XObject")
    if kind == "xref":  # XObject 字典本身是间接对象
        value = doc.xref_object(int(value.split()[0]), compressed=True)
    elif kind != "dict":
        return {}
    return {m.group(1): int(m.group(2))
            for m in re.finditer(r"/([^\s/<>\[\]()]+)\s*(\d+)\s+0\s+R", value)}


def _page_to_user(page: "fitz.Page") -> "fitz.Matrix":
    """未旋转的页面坐标 -> PDF 用户空间。"""
    return ~page.transformation_matrix


# ---------- 读取 ----------

def list_boxes(page: "fitz.Page") -> List[TextBox]:
    doc = page.parent
    boxes: List[TextBox] = []
    to_page = page.transformation_matrix
    # 按 /PEText 识别，不看名字：修改原有文字（涂黑删除）时 MuPDF 会把表单对象改名
    for name, xref in _xobject_names(doc, page).items():
        meta = _decode_meta(doc, xref)
        if meta is None:
            continue
        bbox = _get_array(doc, xref, "BBox")
        if not bbox or len(bbox) != 4:
            continue
        m = _get_array(doc, xref, "Matrix") or [1, 0, 0, 1, 0, 0]
        matrix = fitz.Matrix(*m[:6]) if len(m) >= 6 else fitz.Matrix(1, 1)
        bbox_r = fitz.Rect(bbox)
        rect = bbox_r * matrix * to_page
        rect.normalize()
        boxes.append(TextBox(xref, name, rect, matrix, bbox_r, meta))
    boxes.sort(key=lambda b: b.xref)
    return boxes


def box_at(boxes: Sequence[TextBox], point: "fitz.Point", tolerance: float = 0.0) -> Optional[TextBox]:
    """点击位置下的文字框，重叠时取后加的（显示在上面的）。"""
    for b in reversed(list(boxes)):
        r = fitz.Rect(b.rect)
        r.x0 -= tolerance
        r.y0 -= tolerance
        r.x1 += tolerance
        r.y1 += tolerance
        if r.contains(point):
            return b
    return None


# ---------- 新建 ----------

def text_box_size(text: str, spec: "fonts.FontSpec", bold: bool, italic: bool, size: float):
    """文字框在显示时的宽、高（点），不含留白。"""
    font = fonts.measure_font(spec, bold, italic)
    lines = text.split("\n")
    width = max((font.text_length(line, fontsize=size) for line in lines), default=0)
    asc = font.ascender if font.ascender > 0 else 0.9
    desc = font.descender if font.descender < 0 else -0.2
    height = (len(lines) - 1) * size * LINE_HEIGHT + size * (asc - desc)
    return width, height


def add_text_box(page: "fitz.Page", display_top_left: "fitz.Point", text: str, spec: "fonts.FontSpec",
                 bold: bool, italic: bool, size: float, color: tuple) -> Optional[int]:
    """在页面上加一个文字框，display_top_left 是界面上（旋转后）文字左上角。返回文字框的对象编号。"""
    text = text.replace("\r", "")
    if not text.strip():
        return None
    doc = page.parent
    spec = fonts.pick_font_for_text(spec, text)
    derot = page.derotation_matrix

    # 1. 像以前一样把文字写进页面，记下新增的内容流
    page.wrap_contents()
    before = list(page.get_contents())
    text_edit.add_text(page, display_top_left, text, spec, bold, italic, size, color, LINE_HEIGHT)
    added = [x for x in page.get_contents() if x not in before]
    if not added:
        return None
    content = b"\n".join(doc.xref_stream(x) or b"" for x in added)

    # 2. 这些内容做成一个表单对象，字体引用页面上的同一个字体
    font_xrefs = {f[4]: f[0] for f in page.get_fonts()}
    used = []
    for m in re.finditer(rb"/([^\s/\[\]<>()]+)\s+[-\d.]+\s+Tf", content):
        n = m.group(1).decode("latin-1")
        if n in font_xrefs and n not in used:
            used.append(n)
    font_dict = "".join("/%s %d 0 R" % (n, font_xrefs[n]) for n in used)

    w, h = text_box_size(text, spec, bold, italic, size)
    pad = size * 0.25
    display_rect = fitz.Rect(display_top_left.x - pad, display_top_left.y - pad,
                             display_top_left.x + w + pad, display_top_left.y + h + pad)
    user_rect = display_rect * derot * _page_to_user(page)
    user_rect.normalize()

    xobj = doc.get_new_xref()
    doc.update_object(xobj, "<< /Type /XObject /Subtype /Form >>")
    doc.update_stream(xobj, content)
    doc.xref_set_key(xobj, "BBox", _array([user_rect.x0, user_rect.y0, user_rect.x1, user_rect.y1]))
    doc.xref_set_key(xobj, "Matrix", "[1 0 0 1 0 0]")
    doc.xref_set_key(xobj, "Resources", "<< /Font << %s >> >>" % font_dict)
    meta = dict(text=text, font=spec.key, bold=bool(bold), italic=bool(italic), size=float(size),
                color=[float(c) for c in color])
    doc.xref_set_key(xobj, META_KEY, _encode_meta(meta))

    # 3. 页面内容里只留一句调用
    names = _xobject_names(doc, page)
    k = 0
    while "%s%d" % (NAME_PREFIX, k) in names:
        k += 1
    name = "%s%d" % (NAME_PREFIX, k)
    target, prefix = _resources_target(doc, page)
    doc.xref_set_key(target, prefix + "XObject/" + name, "%d 0 R" % xobj)
    doc.update_stream(added[0], ("q /%s Do Q\n" % name).encode("ascii"))
    keep = before + [added[0]]
    doc.xref_set_key(page.xref, "Contents", "[" + " ".join("%d 0 R" % x for x in keep) + "]")
    return xobj


# ---------- 移动、缩放、删除、修改 ----------

def set_box_rect(page: "fitz.Page", box: TextBox, new_rect: "fitz.Rect") -> None:
    """把文字框移到 new_rect（未旋转坐标）。按宽度等比缩放，文字不会变形。"""
    old = box.rect
    if old.width <= 0 or new_rect.width <= 0:
        return
    s = new_rect.width / old.width
    s = max(MIN_SIZE / box.size, min(s, MAX_SIZE / box.size))
    move = fitz.Matrix(s, 0, 0, s, new_rect.x0 - s * old.x0, new_rect.y0 - s * old.y0)
    to_page = page.transformation_matrix
    m = box.matrix * to_page * move * ~to_page
    page.parent.xref_set_key(box.xref, "Matrix", _array([m.a, m.b, m.c, m.d, m.e, m.f]))


def move_box(page: "fitz.Page", box: TextBox, dx: float, dy: float) -> None:
    set_box_rect(page, box, box.rect + (dx, dy, dx, dy))


def delete_box(page: "fitz.Page", box: TextBox) -> None:
    doc = page.parent
    pattern = re.compile(rb"/" + re.escape(box.name.encode("latin-1")) + rb"\s+Do")
    found = False
    for x in page.get_contents():
        data = doc.xref_stream(x) or b""
        new, n = pattern.subn(b"", data)
        if n:
            found = True
            doc.update_stream(x, new)
    if found:
        target, prefix = _resources_target(doc, page)
        doc.xref_set_key(target, prefix + "XObject/" + box.name, "null")
    else:
        # 找不到调用的地方（内容被别的程序改写过）：让对象本身变空
        doc.update_stream(box.xref, b"")
        doc.xref_set_key(box.xref, META_KEY, "null")


def box_display_top_left(page: "fitz.Page", box: TextBox) -> "fitz.Point":
    """文字框里文字左上角在界面上（旋转后）的位置。"""
    pad = box.size * 0.25
    r = box.rect * page.rotation_matrix
    r.normalize()
    return fitz.Point(r.x0 + pad, r.y0 + pad)


def replace_box(page: "fitz.Page", box: TextBox, text: str, spec: "fonts.FontSpec",
                bold: bool, italic: bool, size: float, color: tuple) -> Optional[int]:
    """修改文字框的内容或样式（文字为空表示删除），左上角位置不变。返回新文字框的对象编号。"""
    top_left = box_display_top_left(page, box)
    delete_box(page, box)
    return add_text_box(page, top_left, text, spec, bold, italic, size, color)
