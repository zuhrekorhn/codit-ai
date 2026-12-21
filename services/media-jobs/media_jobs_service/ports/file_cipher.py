"""Dosyaların şifrelenmesi (ADR 0016, "Her dosyanın kendi anahtarı var").

Her dosyanın kendi rastgele anahtarı var. Anahtar ana anahtarla şifrelenip dosyanın satırında
durur. İkisi de dosyanın kimliğine bağlıdır, başka bir satıra taşınırsa açılmaz.
Gerçek hali adapters/file_cipher.py'de.
"""

import uuid
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, repr=False)
class SealedFile:
    """content depoya yazılır. key_encrypted ve master_key_id dosyanın satırında durur."""

    content: bytes
    key_encrypted: bytes
    master_key_id: str


class FileUnreadableError(Exception):
    """Dosya ya da anahtarı açılmadı: bozulmuş, değiştirilmiş ya da başka bir dosyanın."""


class FileCipher(Protocol):
    def sealed_size(self, size: int) -> int:
        """size baytlık dosyanın şifreli halinin boyutu. Okurken depodaki nesne tam bu boyutta
        olmalı."""
        ...

    async def seal(self, file_id: uuid.UUID, content: bytes) -> SealedFile: ...

    async def open(self, file_id: uuid.UUID, sealed: SealedFile) -> bytes:
        """Satırdaki ana anahtar ayarda yoksa UnavailableError("master-key") (503)."""
        ...
