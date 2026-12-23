"""Kullanıcının yüklediği görsellerin kaydı (ADR 0021). Gerçek hali adapters/sql_uploads.py'de."""

import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol

from media_jobs_service.ports.job_results import NewFile


@dataclass(frozen=True)
class UploadState:
    is_deleted: bool
    recent: int


class Uploads(Protocol):
    async def state(self, workspace_id: uuid.UUID, *, within: timedelta) -> UploadState:
        """Çalışma alanı silinmiş mi ve son sürede kaç görsel yüklemiş."""
        ...

    async def add(self, workspace_id: uuid.UUID, file: NewFile) -> None:
        """Depoya yazılmış görselin satırını ekler. Görsel henüz hiçbir sohbete bağlı değildir."""
        ...
