"""Local OCR. Only rendered pixels cross the process boundary."""
from __future__ import annotations

import os
import shutil
import math
from dataclasses import dataclass
from pathlib import Path

import fitz
from PyQt5.QtCore import QProcess, QProcessEnvironment, QTimer
from PyQt5.QtGui import QImage, QPainter, QTransform


@dataclass
class Line:
    text: str
    bbox: fitz.Rect
    confidence: float


def command(region=False):
    root = Path(__file__).resolve().parents[2]
    env = QProcessEnvironment.systemEnvironment()
    env.insert("OMP_THREAD_LIMIT", "2")
    args = ["stdin", "stdout", "-l", "chi_sim+eng", "--psm", "7" if region else "3",
            "-c", "tessedit_create_tsv=1"]
    if os.name == "nt":
        bundle = root / "build" / "ocr"
        exe = bundle / "tesseract.exe"
        if not exe.exists():
            exe = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Tesseract-OCR/tesseract.exe"
        data = exe.parent / "tessdata"
    else:
        bundle = root / "runtime"
        exe = bundle / "usr/bin/tesseract"
        data = bundle / "usr/share/tesseract-ocr/4.00/tessdata"
        if exe.exists():
            env.insert("LD_LIBRARY_PATH", ":".join(str(bundle / p / "aarch64-linux-gnu")
                                                 for p in ("usr/lib", "lib")))
    if exe.exists():
        if data.is_dir() and os.name == "nt":
            # Windows Tesseract misdecodes non-ASCII absolute paths in TESSDATA_PREFIX.
            env.remove("TESSDATA_PREFIX")
            args.extend(["--tessdata-dir", "tessdata"])
        elif data.is_dir():
            env.insert("TESSDATA_PREFIX", str(data))
        return str(exe), args, env
    return shutil.which("tesseract"), args, env


def parse_tsv(data, transform, native):
    groups = {}
    for row in data.decode("utf-8", "replace").splitlines():
        fields = row.split("\t", 11)
        if len(fields) != 12 or fields[0] != "5" or not fields[-1].strip():
            continue
        x, y, w, h = map(int, fields[6:10])
        rect = fitz.Rect(x, y, x+w, y+h)
        if rect.is_empty:
            continue
        groups.setdefault(tuple(fields[1:5]), []).append((rect, fields[-1].strip(), float(fields[10])))
    result = []
    for words in groups.values():
        line = None
        for r, text, score in words:
            box = r * transform
            if any((box & s.bbox).get_area() > box.get_area() * .35 for s in native):
                line = None
                continue
            gap = r.x0 - prev.x1 if line else 0
            if not line or gap > 1.4 * max(prev.height, r.height):
                line = Line(text, box, score)
                result.append(line)
            else:
                space = (line.text[-1].isascii() and text[0].isascii() and gap > .1 * r.height)
                line.text += (" " if space else "") + text
                line.bbox |= box
                line.confidence = min(line.confidence, score)
            prev = r
    return result


def straighten_line(pix):
    """Estimate small skews on a single, manually selected dark-on-light line."""
    raw = pix.samples
    w, h = pix.width, pix.height
    if w < 4*h or h < 12:
        return raw
    # Compare ink centres in columns, ignoring margins and vertical table rules.
    columns = []
    step = max(1, h // 80)
    for x in range(0, w, max(1, w // 160)):
        ys = [y for y in range(0, h, step) if raw[y*w+x] < 145]
        if 1 < len(ys) < .8*h/step:
            columns.append((x, sum(ys)/len(ys)))
    if len(columns) < 20 or columns[-1][0] - columns[0][0] < w*.6:
        return raw
    cx = sum(x for x, y in columns)/len(columns)
    cy = sum(y for x, y in columns)/len(columns)
    slope = sum((x-cx)*(y-cy) for x, y in columns) / sum((x-cx)**2 for x, y in columns)
    if not .01 < abs(slope) < .18 or abs(slope)*w < h*.14:
        return raw
    img = QImage(raw, w, h, w, QImage.Format_Grayscale8)
    dest = QImage(w, h, QImage.Format_Grayscale8)
    dest.fill(255)
    painter = QPainter(dest)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.setTransform(QTransform().translate(cx, cy).rotate(-math.degrees(math.atan(slope))).translate(-cx, -cy))
    painter.drawImage(0, 0, img)
    painter.end()
    stride = dest.bytesPerLine()
    data = dest.constBits().asstring(stride*h)
    return b"".join(data[i:i+w] for i in range(0, len(data), stride))


class Reader:
    """One cancellable Tesseract process per view. Never share a live PDF across threads."""
    def __init__(self, parent):
        self.parent = parent
        self.proc = None

    def cancel(self):
        proc, self.proc = self.proc, None
        if proc is not None:
            proc.kill()
            proc.deleteLater()

    def start(self, page, region, native, done):
        self.cancel()
        exe, args, env = command(region is not None)
        if not exe:
            done([], "未找到 Tesseract，可直接拖框手动修改。")
            return
        clip = region * page.rotation_matrix if region is not None else page.rect
        scale = min(300 / 72, (16000000 / max(1, clip.get_area())) ** .5, 16000 / max(clip.width, clip.height))
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, colorspace=fitz.csGRAY, annots=False)
        transform = fitz.Matrix(1/scale, 0, 0, 1/scale, pix.x/scale, pix.y/scale) * page.derotation_matrix
        proc = self.proc = QProcess(self.parent)
        proc.setWorkingDirectory(str(Path(exe).resolve().parent))
        proc.setProcessEnvironment(env)
        timer = QTimer(proc)
        timer.setSingleShot(True)

        def finish(error=""):
            if self.proc is not proc:
                return
            timer.stop()
            lines = []
            if not error:
                try:
                    lines = parse_tsv(bytes(proc.readAllStandardOutput()), transform, native)
                except (ValueError, OverflowError):
                    error = "识别结果格式错误"
            self.cancel()
            done(lines, error)

        proc.errorOccurred.connect(lambda _: finish("无法运行 OCR，请检查引擎及语言包。"))
        proc.finished.connect(lambda code, _: finish("识别失败，请检查中英文模型。" if code else ""))
        timer.timeout.connect(lambda: finish("识别超时，可缩小框选范围。"))
        timer.start(60000)
        proc.start(exe, args)
        proc.write(b"P5\n%d %d\n255\n" % (pix.width, pix.height))
        # Manual selection keeps its original PDF rectangle regardless of skew.
        proc.write(straighten_line(pix) if region is not None else pix.samples)
        proc.closeWriteChannel()
