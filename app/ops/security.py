"""加密设置：保存时用 AES-256 加密，权限位按需开放。"""
from __future__ import annotations

from typing import Optional

import fitz


class Security:
    """保存文档时使用的密码设置。user_pw 打开密码，owner_pw 权限密码。"""

    def __init__(self, user_pw: str = "", owner_pw: str = "", allow_print: bool = True,
                 allow_copy: bool = True, allow_modify: bool = True, allow_annotate: bool = True):
        self.user_pw = user_pw
        self.owner_pw = owner_pw or user_pw
        self.allow_print = allow_print
        self.allow_copy = allow_copy
        self.allow_modify = allow_modify
        self.allow_annotate = allow_annotate

    def permissions(self) -> int:
        perm = fitz.PDF_PERM_ACCESSIBILITY
        if self.allow_print:
            perm |= fitz.PDF_PERM_PRINT | fitz.PDF_PERM_PRINT_HQ
        if self.allow_copy:
            perm |= fitz.PDF_PERM_COPY
        if self.allow_modify:
            perm |= fitz.PDF_PERM_MODIFY | fitz.PDF_PERM_ASSEMBLE
        if self.allow_annotate:
            perm |= fitz.PDF_PERM_ANNOTATE | fitz.PDF_PERM_FORM
        return perm

    def save_kwargs(self) -> dict:
        return dict(
            encryption=fitz.PDF_ENCRYPT_AES_256,
            user_pw=self.user_pw,
            owner_pw=self.owner_pw,
            permissions=self.permissions(),
        )


def save_kwargs(security: Optional[Security]) -> dict:
    if security is None:
        return dict(encryption=fitz.PDF_ENCRYPT_NONE)
    return security.save_kwargs()
