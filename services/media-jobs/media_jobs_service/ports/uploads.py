"""Kullanıcının yüklediği görsellerin kaydı (ADR 0021). Gerçek hali adapters/sql_uploads.py'de."""

import uuid
from typing import Protocol

from media_jobs_service.ports.job_results import NewFile


class Uploads(Protocol):
    async def add(self, workspace_id: uuid.UUID, file: NewFile) -> None:
        """Depoya yazılmış görselin satırını ekler. Görsel henüz hiçbir sohbete bağlı değildir."""
        ...
