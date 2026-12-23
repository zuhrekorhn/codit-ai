"""Kullanıcının eklediği görsellerin media-jobs'tan sorulması ve okunması (ADR 0021).

Gerçek hali adapters/media_jobs_files.py'de.
"""

import uuid
from collections.abc import Sequence
from typing import Protocol

from chat_service.domain.completion import LoadedImage
from chat_service.domain.history import AttachedImage


class AttachableImages(Protocol):
    async def check(
        self, workspace_id: uuid.UUID, file_ids: Sequence[uuid.UUID]
    ) -> list[AttachedImage]:
        """Mesaja eklenebilen dosyalar ve ölçüleri. Eklenemeyen dosya listede yoktur.

        media-jobs cevap vermezse ServiceUnavailableError gelir ve istek 503 alır.
        """
        ...


class AttachedFiles(Protocol):
    async def read(self, workspace_id: uuid.UUID, file_id: uuid.UUID) -> LoadedImage | None:
        """Görselin baytları. Dosya silindiyse ya da media-jobs cevap vermiyorsa None."""
        ...
