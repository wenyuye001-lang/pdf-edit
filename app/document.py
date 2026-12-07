"""文档模型：打开、保存、撤销和重做。

所有修改都放在 `with doc.edit("说明", pages=[...]):` 里做：进入时保存一份快照，
出错时自动回滚，结束后发出 changed 信号让界面刷新。
"""
from __future__ import annotations

import contextlib
import os
from typing import List, Optional, Tuple

import fitz
from PyQt5.QtCore import QObject, pyqtSignal

from app.ops.fontsubset import subset_copy
from app.ops.security import Security, save_kwargs

MAX_UNDO_STEPS = 30
MAX_UNDO_BYTES = 400 * 1024 * 1024


class PasswordRequired(Exception):
    pass


class PdfDocument(QObject):
    # 参数是变化的页码列表；None 表示页面结构变了（增删、移动页面），需要全部刷新
    changed = pyqtSignal(object)
    # 文件名、是否已修改、能否撤销重做等状态变了
    stateChanged = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: Optional[fitz.Document] = None
        self.path: Optional[str] = None
        self.security: Optional[Security] = None
        self.modified = False
        self.fonts_added = False
        self._undo: List[Tuple[str, bytes, bool]] = []
        self._redo: List[Tuple[str, bytes, bool]] = []

    # ---------- 基本信息 ----------

    @property
    def is_open(self) -> bool:
        return self.doc is not None

    @property
    def page_count(self) -> int:
        return self.doc.page_count if self.doc else 0

    def page(self, i: int) -> "fitz.Page":
        return self.doc[i]

    @property
    def title(self) -> str:
        return os.path.basename(self.path) if self.path else "未命名.pdf"

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo_label(self) -> str:
        return self._undo[-1][0] if self._undo else ""

    def redo_label(self) -> str:
        return self._redo[-1][0] if self._redo else ""

    # ---------- 打开、新建、关闭 ----------

    def open(self, path: str, password: Optional[str] = None) -> None:
        """打开 PDF。文件内容读进内存，保存时可以直接覆盖原文件。需要密码时抛出 PasswordRequired。"""
        with open(path, "rb") as f:
            data = f.read()
        doc = fitz.open(stream=data, filetype="pdf")
        security = None
        if doc.needs_pass:
            if not password or not doc.authenticate(password):
                doc.close()
                raise PasswordRequired()
            # 保存时沿用密码保护；原来的权限密码不知道，用输入的密码代替
            security = Security(user_pw=password, owner_pw=password)
            # 内部改成不加密的副本，撤销快照和保存都更简单
            doc = fitz.open(stream=doc.tobytes(encryption=fitz.PDF_ENCRYPT_NONE), filetype="pdf")
        if doc.page_count == 0:
            doc.close()
            raise ValueError("这个文件没有页面，或者不是有效的 PDF")
        self._set(doc, os.path.abspath(path), security)

    def open_new(self, doc: "fitz.Document", path: Optional[str] = None) -> None:
        """把内存里生成的文档（比如合并结果）作为新的未保存文档打开。"""
        self._set(doc, path, None)
        self.modified = path is None
        self.stateChanged.emit()

    def _set(self, doc, path, security) -> None:
        if self.doc is not None:
            self.doc.close()
        self.doc = doc
        self.path = path
        self.security = security
        self.modified = False
        self.fonts_added = False
        self._undo.clear()
        self._redo.clear()
        self.changed.emit(None)
        self.stateChanged.emit()

    def close(self) -> None:
        if self.doc is not None:
            self.doc.close()
        self.doc = None
        self.path = None
        self.security = None
        self.modified = False
        self._undo.clear()
        self._redo.clear()
        self.changed.emit(None)
        self.stateChanged.emit()

    # ---------- 修改与撤销 ----------

    def _snapshot(self) -> bytes:
        return self.doc.tobytes(encryption=fitz.PDF_ENCRYPT_NONE)

    def _restore(self, data: bytes) -> None:
        old = self.doc
        self.doc = fitz.open(stream=data, filetype="pdf")
        if old is not None:
            old.close()

    def _trim_undo(self) -> None:
        while len(self._undo) > MAX_UNDO_STEPS:
            self._undo.pop(0)
        total = sum(len(u[1]) for u in self._undo)
        while len(self._undo) > 1 and total > MAX_UNDO_BYTES:
            total -= len(self._undo.pop(0)[1])

    @contextlib.contextmanager
    def edit(self, label: str, pages: Optional[List[int]] = None, uses_fonts: bool = False):
        """修改文档的上下文。pages 为 None 表示页面结构会变。出错时回滚到修改前。"""
        if self.doc is None:
            raise RuntimeError("没有打开的文档")
        snap = self._snapshot()
        try:
            yield self.doc
        except BaseException:
            self._restore(snap)
            self.changed.emit(None)
            raise
        self._undo.append((label, snap, self.modified))
        self._redo.clear()
        self._trim_undo()
        if uses_fonts:
            self.fonts_added = True
        self.modified = True
        self.changed.emit(pages)
        self.stateChanged.emit()

    def undo(self) -> None:
        if not self._undo:
            return
        label, snap, was_modified = self._undo.pop()
        self._redo.append((label, self._snapshot(), self.modified))
        self._restore(snap)
        self.modified = was_modified
        self.changed.emit(None)
        self.stateChanged.emit()

    def redo(self) -> None:
        if not self._redo:
            return
        label, snap, was_modified = self._redo.pop()
        self._undo.append((label, self._snapshot(), self.modified))
        self._restore(snap)
        self.modified = True
        self.changed.emit(None)
        self.stateChanged.emit()

    def set_security(self, security: Optional[Security]) -> None:
        """设置或取消密码，下次保存时生效。"""
        self.security = security
        self.modified = True
        self.stateChanged.emit()

    # ---------- 保存 ----------

    def save(self, path: Optional[str] = None) -> None:
        path = path or self.path
        if not path:
            raise ValueError("请先选择保存位置")
        out = self.doc
        tmp_doc = None
        if self.fonts_added:
            # 嵌入的中文字体很大，保存时只保留用到的字。在副本上做，不影响继续编辑。
            tmp_doc = subset_copy(self._snapshot())
            if tmp_doc is not None:
                out = tmp_doc
        tmp_path = path + ".saving"
        try:
            out.save(tmp_path, garbage=3, deflate=True, **save_kwargs(self.security))
            os.replace(tmp_path, path)
        finally:
            if tmp_doc is not None:
                tmp_doc.close()
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
        self.path = os.path.abspath(path)
        self.modified = False
        self.stateChanged.emit()

    def save_copy(self, doc: "fitz.Document", path: str) -> None:
        """把另一个文档（导出的页面等）保存到文件。"""
        doc.save(path, garbage=3, deflate=True)
