"""checkFiles: yüklenen görseller mesaja eklenebilir mi (media-jobs.yaml, ADR 0021)."""

import uuid
from collections.abc import Sequence
from datetime import timedelta

from media_jobs_service.ports.uploads import AttachableFile, Uploads

# Bir mesaja eklenen en fazla görsel. Sözleşmede ve chat'te de aynı.
MAX_FILES = 5
# Bağlanmayan yükleme 24 saatte silinir (file_cleanup.py). Bağlayan olay kuyrukta gecikebilir, bu
# yüzden silinmesine 12 saatten az kalan görsel mesaja eklenemez.
ATTACHABLE_FOR = timedelta(hours=12)


class CheckFiles:
    def __init__(self, uploads: Uploads) -> None:
        self._uploads = uploads

    async def __call__(
        self, workspace_id: uuid.UUID, file_ids: Sequence[uuid.UUID]
    ) -> list[AttachableFile]:
        """Eklenebilen görseller, istenen sırayla. Eklenemeyen hiç dönmez."""
        found = await self._uploads.attachable(workspace_id, file_ids, newer_than=ATTACHABLE_FOR)
        by_id = {file.id: file for file in found}
        return [by_id[file_id] for file_id in dict.fromkeys(file_ids) if file_id in by_id]
