"""Dosyaların satırları (SCHEMA.md, tbl_media_files). Dosyanın kendisi depoda şifreli durur.

Gerçek hali adapters/sql_stored_files.py'de.
"""

import uuid
from dataclasses import dataclass
from typing import Literal, Protocol

from media_jobs_service.domain.image_file import ContentType


@dataclass(frozen=True, repr=False)
class StoredFile:
    """Okunabilir bir dosya. Silinen dosyanın anahtarı yoktur, o hiç dönmez."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    origin: Literal["generated", "uploaded"]
    object_key: str
    content_type: ContentType
    size_bytes: int
    key_encrypted: bytes
    master_key_id: str


class StoredFiles(Protocol):
    async def readable(self, workspace_id: uuid.UUID, file_id: uuid.UUID) -> StoredFile | None:
        """Çalışma alanının silinmemiş dosyası. Yoksa None."""
        ...
