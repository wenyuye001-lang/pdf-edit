"""保存前的字体子集化：只保留用到的字，让嵌入中文字体后的文件从几 MB 降到几十 KB。

不同版本 PyMuPDF 的子集化各有问题（如 1.24 的默认方式处理黑体、楷体后，文字提取会错乱），
所以每次都逐页核对子集化前后提取出的文字，完全一致才采用。
"""
from __future__ import annotations

from typing import List, Optional

import fitz


def _page_texts(doc: "fitz.Document") -> List[str]:
    return [doc[i].get_text() for i in range(doc.page_count)]


def subset_copy(data: bytes) -> Optional["fitz.Document"]:
    """对 PDF 数据做字体子集化，返回新文档；所有方式都不可靠时返回 None（保持原样）。"""
    original = fitz.open(stream=data, filetype="pdf")
    expected = _page_texts(original)
    original.close()
    # 优先用 fontTools 方式：两个版本里它都能正确处理黑体、楷体和 Noto CJK（CFF 字形）
    for kwargs in ({"fallback": True}, {}):
        doc = fitz.open(stream=data, filetype="pdf")
        try:
            doc.subset_fonts(**kwargs)
            # 重新打开一次，确保核对的是写出后的结果
            check = fitz.open(stream=doc.tobytes(), filetype="pdf")
            ok = _page_texts(check) == expected
            check.close()
        except Exception:
            ok = False
        if ok:
            return doc
        doc.close()
    return None
