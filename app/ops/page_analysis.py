"""Distinguish visible text from invisible OCR on scanned pages."""
from __future__ import annotations

import fitz

from app.ops import text_edit


def hidden_rects(page):
    return [fitz.Rect(t["bbox"]) for t in page.get_texttrace()
            if t["type"] == 3 or t["opacity"] == 0]


def analyze(page):
    spans = text_edit.list_spans(page)
    hidden = hidden_rects(page) if spans else []
    if hidden:
        spans = [s for s in spans if not any(r.contains((s.bbox.tl + s.bbox.br) / 2) for r in hidden)]
    needs_ocr = bool(hidden or not spans or any(
        kind in ("fill-image", "fill-path", "stroke-path") for kind, *_ in page.get_bboxlog()))
    return spans, needs_ocr
