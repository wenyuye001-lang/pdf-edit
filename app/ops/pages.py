"""页面管理：解析页码范围、旋转、删除、插入、移动、合并、拆分、导出。

这里的函数只操作 fitz.Document，不涉及界面，方便单独测试。页码都从 0 开始。
"""
from __future__ import annotations

import os
import re
from typing import List, Optional, Sequence

import fitz


def parse_ranges(text: str, page_count: int) -> List[int]:
    """把 "1-3, 5, 8-" 这样的页码范围（从 1 开始）转成从 0 开始的页码列表。空字符串表示全部页面。"""
    text = (text or "").strip().replace("，", ",").replace("－", "-").replace("—", "-").replace("~", "-")
    if not text:
        return list(range(page_count))
    result: List[int] = []
    for part in re.split(r"[,\s]+", text):
        if not part:
            continue
        m = re.fullmatch(r"(\d*)-(\d*)", part)
        if m:
            a = int(m.group(1)) if m.group(1) else 1
            b = int(m.group(2)) if m.group(2) else page_count
        elif part.isdigit():
            a = b = int(part)
        else:
            raise ValueError("无法识别的页码：%s" % part)
        if a < 1 or b > page_count or a > b:
            raise ValueError("页码超出范围：%s（共 %d 页）" % (part, page_count))
        for i in range(a - 1, b):
            if i not in result:
                result.append(i)
    return result


def format_ranges(pages: Sequence[int]) -> str:
    """把从 0 开始的页码列表转回 "1-3,5" 这种写法。"""
    nums = sorted(set(p + 1 for p in pages))
    parts = []
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        parts.append(str(nums[i]) if i == j else "%d-%d" % (nums[i], nums[j]))
        i = j + 1
    return ",".join(parts)


def rotate_pages(doc: "fitz.Document", pages: Sequence[int], delta: int) -> None:
    for i in pages:
        page = doc[i]
        page.set_rotation((page.rotation + delta) % 360)


def delete_pages(doc: "fitz.Document", pages: Sequence[int]) -> None:
    if len(set(pages)) >= doc.page_count:
        raise ValueError("不能删除全部页面")
    for i in sorted(set(pages), reverse=True):
        doc.delete_page(i)


def _page_size(doc: "fitz.Document", near: int):
    if doc.page_count == 0:
        return fitz.paper_size("a4")
    r = doc[max(0, min(near, doc.page_count - 1))].rect
    return r.width, r.height


def insert_blank(doc: "fitz.Document", at: int, width: Optional[float] = None,
                 height: Optional[float] = None) -> None:
    """在第 at 页之前插入空白页（at = page_count 表示加在最后），默认和相邻页面一样大。"""
    if width is None or height is None:
        width, height = _page_size(doc, at if at < doc.page_count else at - 1)
    doc.new_page(pno=at if at < doc.page_count else -1, width=width, height=height)


def insert_image_page(doc: "fitz.Document", at: int, image_path: str) -> None:
    """把图片做成一页插入，页面大小按 A4，图片等比居中。"""
    w, h = fitz.paper_size("a4")
    img = fitz.Pixmap(image_path)
    if img.width > img.height:
        w, h = h, w
    page = doc.new_page(pno=at if at < doc.page_count else -1, width=w, height=h)
    margin = 18
    page.insert_image(fitz.Rect(margin, margin, w - margin, h - margin), filename=image_path,
                      keep_proportion=True)


def insert_pdf(doc: "fitz.Document", other: "fitz.Document", at: int,
               pages: Optional[Sequence[int]] = None) -> int:
    """把另一个 PDF 的页面插到第 at 页之前，返回插入的页数。"""
    if pages is None:
        pages = list(range(other.page_count))
    start = at if at < doc.page_count else -1
    count = 0
    for k, p in enumerate(pages):
        pos = -1 if start == -1 else start + k
        doc.insert_pdf(other, from_page=p, to_page=p, start_at=pos)
        count += 1
    return count


def move_pages(doc: "fitz.Document", pages: Sequence[int], dest: int) -> List[int]:
    """把 pages 这些页移动到原第 dest 页之前（dest = page_count 表示移到最后）。返回移动后它们的新页码。"""
    moving = sorted(set(pages))
    rest = [i for i in range(doc.page_count) if i not in moving]
    insert_at = len([i for i in rest if i < dest])
    order = rest[:insert_at] + moving + rest[insert_at:]
    if order != list(range(doc.page_count)):
        doc.select(order)
    return list(range(insert_at, insert_at + len(moving)))


def extract(doc: "fitz.Document", pages: Sequence[int]) -> "fitz.Document":
    """把指定的页复制成一个新文档（保留批注、链接等）。"""
    new = fitz.open(stream=doc.tobytes(), filetype="pdf")
    new.select(list(pages))
    return new


def merge(paths: Sequence[str], passwords: Optional[dict] = None) -> "fitz.Document":
    """按顺序合并多个 PDF 文件，返回新文档。"""
    out = fitz.open()
    for path in paths:
        src = fitz.open(path)
        if src.needs_pass:
            pw = (passwords or {}).get(path)
            if not pw or not src.authenticate(pw):
                raise ValueError("文件需要密码：%s" % os.path.basename(path))
        out.insert_pdf(src)
        src.close()
    return out


def split_groups(doc: "fitz.Document", mode: str, value: str = "") -> List[List[int]]:
    """计算拆分方案。mode: single 每页一个文件；every 每 N 页一个文件；ranges 按分号分隔的页码范围。"""
    n = doc.page_count
    if mode == "single":
        return [[i] for i in range(n)]
    if mode == "every":
        step = int(value)
        if step < 1:
            raise ValueError("每份页数至少为 1")
        return [list(range(i, min(i + step, n))) for i in range(0, n, step)]
    if mode == "ranges":
        groups = [g for g in re.split(r"[;；\n]+", value) if g.strip()]
        if not groups:
            raise ValueError("请填写页码范围，多份之间用分号隔开")
        return [parse_ranges(g, n) for g in groups]
    raise ValueError("未知的拆分方式：%s" % mode)


def split(doc: "fitz.Document", groups: List[List[int]], out_dir: str, base_name: str) -> List[str]:
    """按 split_groups 的结果把文档拆成多个文件，返回生成的文件路径。"""
    paths = []
    data = doc.tobytes()
    for k, group in enumerate(groups, 1):
        part = fitz.open(stream=data, filetype="pdf")
        part.select(group)
        path = os.path.join(out_dir, "%s_%s.pdf" % (base_name, format_ranges(group).replace(",", "_")))
        if os.path.exists(path):
            path = os.path.join(out_dir, "%s_第%d份.pdf" % (base_name, k))
        part.save(path, garbage=3, deflate=True)
        part.close()
        paths.append(path)
    return paths
