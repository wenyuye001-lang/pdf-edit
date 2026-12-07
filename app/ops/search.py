"""全文搜索。"""
from __future__ import annotations

from typing import List, Tuple

import fitz


def search(doc: "fitz.Document", text: str, max_hits: int = 5000) -> List[Tuple[int, "fitz.Rect"]]:
    """返回 [(页码, 命中区域)]，不区分大小写，区域坐标是未旋转的页面坐标。"""
    text = text.strip()
    hits: List[Tuple[int, fitz.Rect]] = []
    if not text:
        return hits
    for pno in range(doc.page_count):
        for r in doc[pno].search_for(text):
            hits.append((pno, fitz.Rect(r)))
            if len(hits) >= max_hits:
                return hits
    return hits
