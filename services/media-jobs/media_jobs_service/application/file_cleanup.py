"""İşaretli dosyaların depodan ve kayıttan silinmesi (SCHEMA.md, "Dosyanın silinmesi").

Dosya işaretlenince anahtarı silinir ve açılamaz olur, silmenin anı odur. Bu döngü nesneyi ve satırı
sonra siler. Sıra değişmez: önce nesne, sonra satır. Depoya ulaşılamazsa satır anahtarsız kalır ve
bir sonraki tur yeniden dener.
"""

import asyncio
import logging
from datetime import timedelta

from media_jobs_service.application.sweeps import STORAGE_WAIT_SECONDS, TURN_SECONDS
from media_jobs_service.ports.file_deletions import FileDeletions, MarkedFile
from media_jobs_service.ports.file_store import FileStore
from media_jobs_service.ports.unavailable import UnavailableError

logger = logging.getLogger(__name__)

# Döngünün aralığı. Sohbet ya da hesap silinince anahtar hemen gider, nesne en geç bu kadar sonra.
FILE_CLEANUP_EVERY = timedelta(minutes=10)
# Bir partide alınan en fazla dosya. Tur satır kalmayana ya da süre dolana kadar parti alır.
BATCH = 100


class DeleteMarkedFiles:
    """call_seconds bir depo çağrısının en kötü süresidir. Silme ancak tura o kadar süre kaldıysa
    başlar. Başlamış bir depo çağrısı iptal edilemez, böylece tur ve kapanış süresinde biter."""

    def __init__(
        self,
        files: FileDeletions,
        store: FileStore,
        *,
        call_seconds: float,
        turn_seconds: float = TURN_SECONDS,
    ) -> None:
        self._files = files
        self._store = store
        self._call_seconds = call_seconds
        self._turn_seconds = turn_seconds

    async def __call__(self) -> bool:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._turn_seconds
        # Hesap silinirken süren işin dosyası sonra gelir. Tur her seferinde bakar.
        if late := await self._files.mark_late():
            logger.info("files.late_marked", extra={"count": late})
        while batch := await self._files.marked_files(limit=BATCH):
            succeeded = True
            for file in batch:
                spare = deadline - loop.time() - self._call_seconds
                if spare < 0:
                    return False
                succeeded = await self._delete(file, spare) and succeeded
            # Silinemeyen satırlar bir sonraki partide yine gelirdi. Tur burada biter.
            if not succeeded:
                return False
            if len(batch) < BATCH:
                break
        return True

    async def _delete(self, file: MarkedFile, spare: float) -> bool:
        try:
            await self._store.delete(file.object_key, wait=min(spare, STORAGE_WAIT_SECONDS))
        except UnavailableError:
            logger.warning("files.delete_failed", extra={"file_id": str(file.id)})
            return False
        await self._files.forget(file.id)
        return True
