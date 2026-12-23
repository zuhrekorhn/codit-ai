"""Kullanıcının eklediği görselin media-jobs'tan okunması (ADR 0021).

Gerçek hali adapters/media_jobs_files.py'de.
"""

import uuid
from typing import Protocol

from chat_service.domain.completion import LoadedImage


class AttachedFiles(Protocol):
    async def read(self, workspace_id: uuid.UUID, file_id: uuid.UUID) -> LoadedImage | None:
        """Görselin baytları. Dosya silindiyse ya da media-jobs cevap vermiyorsa None."""
        ...
