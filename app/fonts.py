"""字体管理：查找系统中文字体，把字体写进 PDF 页面，按原文字体挑最接近的替代字体。"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
from typing import Dict, List, Optional, Tuple

import fitz

# 字体类别
SANS, SERIF, KAI, FANG, LATIN = "sans", "serif", "kai", "fang", "latin"

# 文件名或字体族名里的关键字 -> 类别（按顺序匹配，先匹配到的为准）
_CATEGORY_KEYWORDS = [
    (FANG, ("fang", "仿宋")),
    (KAI, ("kai", "楷", "ukai")),
    (SERIF, ("song", "sun", "ming", "serif", "宋", "明", "shusong")),
    (SANS, ("hei", "yahei", "sans", "deng", "黑", "雅黑", "等线", "droid", "wqy", "noto")),
]

# Windows 上常见的中文字体文件
_WINDOWS_FONTS = [
    # (文件名, 显示名, PDF 里常见的字体名)
    ("simsun.ttc", "宋体", ("SimSun", "NSimSun", "宋体")),
    ("simhei.ttf", "黑体", ("SimHei", "黑体")),
    ("simkai.ttf", "楷体", ("KaiTi", "SimKai", "KaiTi_GB2312", "楷体")),
    ("simfang.ttf", "仿宋", ("FangSong", "SimFang", "FangSong_GB2312", "仿宋")),
    ("msyh.ttc", "微软雅黑", ("Microsoft YaHei", "MicrosoftYaHei", "微软雅黑")),
    ("Deng.ttf", "等线", ("DengXian", "等线")),
]

# Linux 上按文件名识别的常见中文字体（fc-list 不可用时用）
_LINUX_HINTS = (
    "notosanscjk", "notoserifcjk", "sourcehan", "wqy", "droidsansfallback",
    "simsun", "simhei", "simkai", "simfang", "msyh", "fz", "ukai", "uming",
    "kylin", "ubuntu", "arphic",
)

# 不适合正文的字体（点阵字体、符号字体等）
_EXCLUDE = ("unifont", "emoji", "symbol", "dingbat", "點陣", "点阵", "bitmap")

_CJK_TEXT_HINTS = ("song", "sun", "hei", "kai", "fang", "ming", "yahei", "gb", "cjk",
                   "宋", "黑", "楷", "仿", "fz", "stsong", "stheiti", "dengxian")


class FontSpec:
    """一种可选字体。kind: base14 / file / builtin。"""

    def __init__(self, key: str, label: str, kind: str, category: str,
                 base14: Optional[str] = None, path: Optional[str] = None, index: int = 0,
                 aliases=()):
        self.key = key
        self.label = label
        self.kind = kind
        self.category = category
        self.base14 = base14  # helv / tiro / cour
        self.path = path
        self.index = index  # 字体集合文件（.ttc）里的第几个字体
        # 用来和 PDF 里原文字体名比对的名字（已规范化）
        self.aliases = {_norm_name(a) for a in aliases if a}

    @property
    def is_cjk(self) -> bool:
        return self.kind != "base14"

    def __repr__(self) -> str:  # pragma: no cover
        return "FontSpec(%s, %s)" % (self.key, self.label)


_BASE14 = [
    FontSpec("helv", "Helvetica（西文无衬线）", "base14", LATIN, base14="helv"),
    FontSpec("tiro", "Times（西文衬线）", "base14", LATIN, base14="tiro"),
    FontSpec("cour", "Courier（西文等宽）", "base14", LATIN, base14="cour"),
]
_BASE14_VARIANTS = {
    # (常规, 粗体, 斜体, 粗斜体)
    "helv": ("helv", "hebo", "heit", "hebi"),
    "tiro": ("tiro", "tibo", "tiit", "tibi"),
    "cour": ("cour", "cobo", "coit", "cobi"),
}
BUILTIN_CJK = FontSpec("builtin-cjk", "内置中文字体（Droid Sans Fallback）", "builtin", SANS)

_fonts_cache: Optional[List[FontSpec]] = None
_fitz_font_cache: Dict[str, "fitz.Font"] = {}
_builtin_buffer: Optional[bytes] = None
_face_cache: Dict[Tuple[str, int], Optional[bytes]] = {}


def _category_of(text: str) -> str:
    low = text.lower()
    for cat, words in _CATEGORY_KEYWORDS:
        for w in words:
            if w in low:
                return cat
    return SANS


def _norm_name(name: str) -> str:
    """字体名规范化：小写，去掉空格、横线、下划线、逗号。"""
    return re.sub(r"[\s\-_,]", "", (name or "").lower())


def _scan_fc_list() -> List[Tuple[str, int, str, List[str]]]:
    """用 fc-list 找中文字体，返回 [(路径, 集合内序号, 字体族名)]。"""
    try:
        out = subprocess.run(
            ["fc-list", ":lang=zh", "--format", "%{file}\t%{index}\t%{family}\t%{style}\n"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10,
        ).stdout.decode("utf-8", "replace")
    except Exception:
        return []
    result = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        path, index, family = parts[0].strip(), parts[1].strip(), parts[2].strip()
        style = parts[3].lower() if len(parts) > 3 else ""
        if not path.lower().endswith((".ttf", ".otf", ".ttc", ".otc")):
            continue
        if any(x in line.lower() for x in _EXCLUDE):
            continue
        heavy = any(w in style for w in ("bold", "light", "thin", "heavy", "black", "demi", "extra"))
        regular = any(w in style for w in ("regular", "normal", "book", "常规"))
        if heavy and not regular:
            continue
        # 多语言族名，优先取中文名
        names = [n for n in family.split(",") if n]
        zh = [n for n in names if any("\u4e00" <= ch <= "\u9fff" for ch in n)]
        label = (zh or names or [os.path.basename(path)])[0]
        # Noto/思源 CJK 的日文、韩文版本字形和中文规范不同，不列出
        if re.search(r"CJK ?(JP|KR)\b|\b(JP|KR)$", label):
            continue
        try:
            idx = int(index)
        except ValueError:
            idx = 0
        result.append((path, idx, label, names))
    return result


def _scan_dirs() -> List[Tuple[str, int, str, List[str]]]:
    result = []
    if sys.platform.startswith("win"):
        dirs = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
                os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts")]
        for d in dirs:
            for fname, label, names in _WINDOWS_FONTS:
                p = os.path.join(d, fname)
                if os.path.isfile(p):
                    result.append((p, 0, label, list(names)))
        return result
    dirs = ["/usr/share/fonts", "/usr/local/share/fonts",
            os.path.expanduser("~/.fonts"), os.path.expanduser("~/.local/share/fonts")]
    for d in dirs:
        for root, _subdirs, files in os.walk(d):
            for f in files:
                low = f.lower()
                if low.endswith((".ttf", ".otf", ".ttc")) and any(h in low for h in _LINUX_HINTS):
                    if "bold" in low or "light" in low or "thin" in low:
                        continue
                    stem = os.path.splitext(f)[0]
                    result.append((os.path.join(root, f), 0, stem, [stem]))
    return result


def _rank(spec: FontSpec) -> int:
    """同一类字体里的排序：简体中文优先，繁体、等宽、微软雅黑往后排。"""
    label = spec.label
    rank = 0
    if re.search(r"\b(HK|TC|TW)\b", label) or "繁" in label:
        rank += 4
    if "mono" in label.lower() or "等寬" in label or "等宽" in label:
        rank += 2
    if "msyh" in os.path.basename(spec.path or "").lower():
        rank += 1  # 微软雅黑把空格和不换行空格画成同一个字形，不作默认
    return rank


def available_fonts() -> List[FontSpec]:
    """全部可选字体：系统中文字体、内置中文字体、西文标准字体。"""
    global _fonts_cache
    if _fonts_cache is not None:
        return _fonts_cache
    found: List[Tuple[str, int, str, List[str]]] = []
    if not sys.platform.startswith("win"):
        found = _scan_fc_list()
    if not found:
        found = _scan_dirs()
    specs: List[FontSpec] = []
    seen_paths = set()
    seen_labels = set()
    for path, index, label, names in found:
        real = os.path.realpath(path)
        if (real, index) in seen_paths or label in seen_labels:
            continue
        seen_paths.add((real, index))
        seen_labels.add(label)
        cat = _category_of(label + " " + os.path.basename(path))
        key = "file-" + hashlib.md5(("%s#%d" % (real, index)).encode("utf-8")).hexdigest()[:8]
        stem = os.path.splitext(os.path.basename(path))[0]
        specs.append(FontSpec(key, label, "file", cat, path=path, index=index,
                              aliases=list(names) + [label, stem]))
    order = {SANS: 0, SERIF: 1, KAI: 2, FANG: 3}
    specs.sort(key=lambda s: (order.get(s.category, 9), _rank(s), s.label))
    _fonts_cache = specs + [BUILTIN_CJK] + list(_BASE14)
    return _fonts_cache


def font_by_key(key: str) -> FontSpec:
    for s in available_fonts():
        if s.key == key:
            return s
    return default_cjk()


def default_cjk(category: str = SANS) -> FontSpec:
    cjk = [s for s in available_fonts() if s.kind == "file"]
    for s in cjk:
        if s.category == category:
            return s
    return cjk[0] if cjk else BUILTIN_CJK


def _builtin_cjk_buffer() -> bytes:
    global _builtin_buffer
    if _builtin_buffer is None:
        _builtin_buffer = fitz.Font("cjk").buffer
    return _builtin_buffer


def pdf_font_name(spec: FontSpec, bold: bool = False, italic: bool = False) -> str:
    """写进 PDF 页面资源时用的字体名。"""
    if spec.kind == "base14":
        variants = _BASE14_VARIANTS[spec.base14]
        return variants[(1 if bold else 0) + (2 if italic else 0)]
    if spec.kind == "builtin":
        return "PEcjk"
    return "PE" + spec.key.split("-")[-1]


def ensure_font(page: "fitz.Page", spec: FontSpec, bold: bool = False, italic: bool = False) -> str:
    """确保字体已经加到页面上，返回字体名，可直接传给 insert_text 的 fontname。"""
    name = pdf_font_name(spec, bold, italic)
    if spec.kind == "base14":
        return name
    if spec.kind == "builtin":
        page.insert_font(fontname=name, fontbuffer=_builtin_cjk_buffer())
    else:
        data = font_face_data(spec)
        if data is not None:
            page.insert_font(fontname=name, fontbuffer=data)
        else:
            page.insert_font(fontname=name, fontfile=spec.path)
    return name


def font_face_data(spec: FontSpec) -> Optional[bytes]:
    """字体集合文件（.ttc/.otc）不能整个嵌进 PDF：用 fontTools 取出其中一个字体。

    普通 .ttf/.otf 返回 None，直接用文件。没装 fontTools 时也返回 None（整个文件嵌入，能显示但文件大）。
    """
    if spec.kind != "file" or not spec.path or not spec.path.lower().endswith((".ttc", ".otc")):
        return None
    key = (spec.path, spec.index)
    if key not in _face_cache:
        try:
            import io
            from fontTools.ttLib import TTCollection
            col = TTCollection(spec.path, lazy=True)
            buf = io.BytesIO()
            col.fonts[spec.index if spec.index < len(col.fonts) else 0].save(buf)
            _face_cache[key] = buf.getvalue()
        except Exception:
            _face_cache[key] = None
    return _face_cache[key]


_TU_MARK = b"%PE-ToUnicode"


def _parse_tounicode(data: bytes) -> Dict[int, int]:
    """解析本程序写的 ToUnicode（只有 bfchar）。"""
    mapping: Dict[int, int] = {}
    body = b"\n".join(re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S))
    for m in re.finditer(rb"<([0-9a-fA-F]{4})>[ \t]*<([0-9a-fA-F]{4,8})>", body):
        gid = int(m.group(1), 16)
        hexs = m.group(2).decode()
        units = [int(hexs[i:i + 4], 16) for i in range(0, len(hexs), 4)]
        if len(units) == 2 and 0xD800 <= units[0] <= 0xDBFF:
            cp = 0x10000 + ((units[0] - 0xD800) << 10) + (units[1] - 0xDC00)
        else:
            cp = units[0]
        mapping[gid] = cp
    return mapping


def _utf16_hex(cp: int) -> str:
    if cp > 0xFFFF:
        cp -= 0x10000
        return "%04x%04x" % (0xD800 + (cp >> 10), 0xDC00 + (cp & 0x3FF))
    return "%04x" % cp


def _build_tounicode(mapping: Dict[int, int]) -> bytes:
    lines = [
        "/CIDInit /ProcSet findresource begin", _TU_MARK.decode(), "12 dict begin", "begincmap",
        "/CIDSystemInfo <</Registry(Adobe)/Ordering(UCS)/Supplement 0>> def",
        "/CMapName /Adobe-Identity-UCS def", "/CMapType 2 def",
        "1 begincodespacerange", "<0000> <FFFF>", "endcodespacerange",
    ]
    items = sorted(mapping.items())
    for i in range(0, len(items), 100):
        chunk = items[i:i + 100]
        lines.append("%d beginbfchar" % len(chunk))
        lines.extend("<%04x> <%s>" % (gid, _utf16_hex(cp)) for gid, cp in chunk)
        lines.append("endbfchar")
    lines += ["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"]
    return "\n".join(lines).encode("ascii")


def fix_tounicode(page: "fitz.Page", fontname: str, spec: FontSpec, text: str) -> None:
    """修正嵌入字体的 ToUnicode 映射表。

    很多中文字体里，几个字符共用同一个字形（如“行”和兼容汉字 U+FA08、空格和不换行空格），
    MuPDF 生成的映射表可能指向兼容字符，导致复制、搜索出来的文字不对。
    这里把映射表改成只包含实际写入过的字，并映射到写入时的原字符。
    """
    if spec.kind == "base14":
        return
    doc = page.parent
    xref = 0
    for f in page.get_fonts():
        if f[4] == fontname:
            xref = f[0]
            break
    if not xref:
        return
    kind, value = doc.xref_get_key(xref, "ToUnicode")
    if kind != "xref":
        return
    tu_xref = int(value.split()[0])
    old = doc.xref_stream(tu_xref) or b""
    mapping = _parse_tounicode(old) if _TU_MARK in old else {}
    font = measure_font(spec)
    changed = _TU_MARK not in old
    for ch in set(text):
        gid = font.has_glyph(ord(ch))
        if gid and gid not in mapping:
            mapping[gid] = ord(ch)
            changed = True
    if not changed:
        return
    doc.update_stream(tu_xref, _build_tounicode(mapping))
    # MuPDF 缓存了已加载的字体和旧映射表，清掉缓存让新映射表立即生效
    fitz.TOOLS.store_shrink(100)


def insert_text(page: "fitz.Page", point, text: str, spec: FontSpec, bold: bool = False,
                italic: bool = False, **kwargs) -> None:
    """把文字写进页面：加字体、写字、修正映射表。kwargs 原样传给 page.insert_text。"""
    fontname = ensure_font(page, spec, bold, italic)
    page.insert_text(point, text, fontname=fontname, **kwargs)
    fix_tounicode(page, fontname, spec, text)


def measure_font(spec: FontSpec, bold: bool = False, italic: bool = False) -> "fitz.Font":
    """用于计算文字宽度、上升高度的 fitz.Font 对象（有缓存）。"""
    name = pdf_font_name(spec, bold, italic)
    font = _fitz_font_cache.get(name)
    if font is None:
        if spec.kind == "base14":
            font = fitz.Font(name)
        elif spec.kind == "builtin":
            font = fitz.Font("cjk")
        else:
            data = font_face_data(spec)
            font = fitz.Font(fontbuffer=data) if data is not None else fitz.Font(fontfile=spec.path)
        _fitz_font_cache[name] = font
    return font


def needs_cjk(text: str) -> bool:
    """文字里有西文标准字体写不出来的字符（超出 Latin-1），就要用中文字体。"""
    return any(ord(ch) > 0xFF for ch in text)


_SPACE_CHARS = "\u00a0\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f\u205f"
_LINE_BREAK_CHARS = "\u2028\u2029\x0b\x0c"
_STRIP_CHARS = "\x00\u200b\u200c\u200d\ufeff\u2060"


def normalize_text(text: str) -> str:
    """规范化用户输入或粘贴的文本，避免换行符、制表符、特殊空格和不可见控制字符导致丢字或乱码。"""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for ch in _LINE_BREAK_CHARS:
        if ch in text:
            text = text.replace(ch, "\n")
    if "\t" in text:
        text = text.replace("\t", "    ")
    for ch in _SPACE_CHARS:
        if ch in text:
            text = text.replace(ch, " ")
    out = []
    for ch in text:
        if ch in _STRIP_CHARS:
            continue
        code = ord(ch)
        if code < 32 and ch != "\n":
            continue
        out.append(ch)
    return "".join(out)


def font_has_glyph(spec: FontSpec, ch: str, bold: bool = False, italic: bool = False) -> bool:
    """检查字体是否包含该字符的字形。"""
    if ch in (" ", "\n"):
        return True
    if spec.kind == "base14" and ord(ch) > 0xFF:
        return False
    return bool(measure_font(spec, bold, italic).has_glyph(ord(ch)))


def fallback_font_for_char(spec: FontSpec, ch: str, bold: bool = False, italic: bool = False) -> FontSpec:
    """当所选字体缺少某个字符（如 ✓、•、特殊符号）时，自动找一个包含该字形的字体，避免丢字。"""
    if font_has_glyph(spec, ch, bold, italic):
        return spec
    # 优先内置中文字体（字形覆盖面广，且跨平台一致）
    if spec.key != BUILTIN_CJK.key and font_has_glyph(BUILTIN_CJK, ch):
        return BUILTIN_CJK
    for cand in available_fonts():
        if cand.key in (spec.key, BUILTIN_CJK.key):
            continue
        if font_has_glyph(cand, ch, bold, italic):
            return cand
    return spec


def split_font_runs(text: str, spec: FontSpec, bold: bool = False, italic: bool = False) -> List[Tuple[str, FontSpec]]:
    """按字符可用的字体拆分成连续片段。绝大多数情况全部字形都在主字体内，只返回 1 段。"""
    if not text:
        return []
    runs: List[Tuple[str, FontSpec]] = []
    cur_spec: Optional[FontSpec] = None
    buf: List[str] = []
    for ch in text:
        s = spec if ch == " " else fallback_font_for_char(spec, ch, bold, italic)
        if cur_spec is None:
            cur_spec = s
            buf = [ch]
        elif s.key == cur_spec.key:
            buf.append(ch)
        else:
            runs.append(("".join(buf), cur_spec))
            cur_spec = s
            buf = [ch]
    if buf and cur_spec is not None:
        runs.append(("".join(buf), cur_spec))
    return runs


def measure_text_width(text: str, spec: FontSpec, bold: bool = False, italic: bool = False,
                       size: float = 12.0) -> float:
    """按实际使用的字体（含缺字回退）精确计算一行文字的宽度（点）。"""
    if not text:
        return 0.0
    total = 0.0
    for run_text, run_spec in split_font_runs(text, spec, bold, italic):
        total += measure_font(run_spec, bold, italic).text_length(run_text, fontsize=size)
    return total


def insert_styled_run(page: "fitz.Page", point: "fitz.Point", text: str, spec: FontSpec,
                      bold: bool = False, italic: bool = False, fontsize: float = 12.0,
                      color: tuple = (0, 0, 0), rotate: int = 0,
                      morph: Optional[tuple] = None) -> None:
    """写入一段带样式的文字。中文字体也支持粗体（描边加粗）和斜体（倾斜变换）。"""
    kwargs = dict(fontsize=fontsize, color=color, rotate=rotate)
    if spec.kind != "base14":
        if bold:
            kwargs["fill"] = color
            kwargs["render_mode"] = 2
            kwargs["border_width"] = 0.035
        if italic and morph is None:
            shear = fitz.Matrix(1, 0, 0.22, 1, 0, 0)
            if rotate:
                shear = fitz.Matrix(-rotate) * shear * fitz.Matrix(rotate)
            morph = (point, shear)
    if morph is not None:
        kwargs["morph"] = morph
    insert_text(page, point, text, spec, bold, italic, **kwargs)


def find_font_by_name(name: str) -> Optional[FontSpec]:
    """按 PDF 里的字体名（如 SimSun、FangSong_GB2312,Bold）找系统里同名的字体。"""
    norm = _norm_name(name)
    if "+" in norm:
        norm = norm.split("+", 1)[1]
    norm = re.sub(r"(bold|italic|oblique|regular|normal|medium|light)+$", "", norm)
    if len(norm) < 3:
        return None
    files = [s for s in available_fonts() if s.kind == "file"]
    for s in files:
        if norm in s.aliases:
            return s
    for s in files:  # 包含关系，如 fangsonggb2312 包含 fangsong
        if any(len(a) >= 4 and a.isascii() and a in norm for a in s.aliases):
            return s
    return None


def match_font(orig_name: str, flags: int, text: str) -> Tuple[FontSpec, bool, bool]:
    """按原文的字体名和样式标志，挑最接近的替代字体，返回 (字体, 粗体, 斜体)。

    flags 是 PyMuPDF 的 span flags：2 斜体，4 衬线，8 等宽，16 粗体。
    """
    low = (orig_name or "").lower()
    if "+" in low:  # 去掉子集前缀，如 ABCDEF+SimSun
        low = low.split("+", 1)[1]
    bold = bool(flags & 16) or "bold" in low or "black" in low or "heavy" in low
    italic = bool(flags & 2) or "italic" in low or "oblique" in low
    same = find_font_by_name(low)
    if same is not None:  # 系统里有同名字体：直接用，改过的字和原文看起来一样
        return same, bold, italic
    cjk_font = any(h in low for h in _CJK_TEXT_HINTS) or any(ord(c) > 0x2E80 for c in low)
    if needs_cjk(text) or cjk_font:
        cat = _category_of(low) if cjk_font else (SERIF if flags & 4 else SANS)
        return default_cjk(cat), bold, italic
    if flags & 8 or "courier" in low or "mono" in low:
        base = "cour"
    elif flags & 4 or "times" in low or "roman" in low or "serif" in low or "georgia" in low:
        base = "tiro"
    else:
        base = "helv"
    return font_by_key(base), bold, italic


def pick_font_for_text(spec: FontSpec, text: str) -> FontSpec:
    """西文标准字体写不了中文：文字里有中文时自动换成中文字体。"""
    if spec.kind == "base14" and needs_cjk(text):
        return default_cjk(SERIF if spec.base14 == "tiro" else SANS)
    return spec
