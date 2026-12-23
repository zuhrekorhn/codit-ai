"""İşaretli dosyaların depodan ve kayıttan silinmesi (SCHEMA.md, "Dosyanın silinmesi").

Dosya işaretlenince anahtarı silinir ve açılamaz olur, silmenin anı odur. Bu döngü nesneyi ve satırı
sonra siler. Sıra değişmez: önce nesne, sonra satır. Depoya ulaşılamazsa satır anahtarsız kalır ve
bir sonraki tur yeniden dener.

Silinen hesabın depodaki öneki de listelenir. Kaydı hiç yazılmamış nesne böyle bulunur (ADR 0016).
"""

import asyncio
import logging
import re
from datetime import timedelta

from media_jobs_service.application.sweeps import STORAGE_WAIT_SECONDS, TURN_SECONDS
from media_jobs_service.ports.file_deletions import FileDeletions, MarkedFile
from media_jobs_service.ports.file_store import FileStore
from media_jobs_service.ports.stored_objects import ClosedPrefixes, ObjectListing
from media_jobs_service.ports.unavailable import UnavailableError

logger = logging.getLogger(__name__)

# Döngünün aralığı. Sohbet ya da hesap silinince anahtar hemen gider, nesne en geç bu kadar sonra.
FILE_CLEANUP_EVERY = timedelta(minutes=10)
# Yüklenip hiçbir mesajla gönderilmeyen dosyanın ömrü (ADR 0021).
UNATTACHED_UPLOADS_KEPT_FOR = timedelta(hours=24)
# Bir partide alınan en fazla dosya. Tur satır kalmayana ya da süre dolana kadar parti alır.
BATCH = 100
# Silinen hesabın öneki bu süre boyunca her turda listelenir. İş en geç 6 dakikada süpürülür
# (sweeps.py), geç yazılan nesne de böyle bulunur. DATA_RETENTION.md'deki 2 saatin içinde kalır.
CLOSED_PREFIX_LISTED_FOR = timedelta(hours=1)
# S3'ün bir sayfada verdiği en fazla anahtar.
PAGE_SIZE = 1000
_FILE_NAME = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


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
        if unattached := await self._files.mark_unattached(older_than=UNATTACHED_UPLOADS_KEPT_FOR):
            logger.info("files.unattached_marked", extra={"count": unattached})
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


class DeleteUnrecordedObjects:
    """Silinen hesapların önekinde kaydı olmayan nesneleri siler.

    Yalnızca {workspace_id}/{uuid} biçimindeki anahtarlar aday olur, başka biçime dokunulmaz. Kaydı
    olan nesneyi işaretli satırıyla DeleteMarkedFiles siler.
    """

    def __init__(
        self,
        files: ClosedPrefixes,
        listing: ObjectListing,
        store: FileStore,
        *,
        call_seconds: float,
        turn_seconds: float = TURN_SECONDS,
        page_size: int = PAGE_SIZE,
    ) -> None:
        self._files = files
        self._listing = listing
        self._store = store
        self._call_seconds = call_seconds
        self._turn_seconds = turn_seconds
        self._page_size = page_size

    async def __call__(self) -> bool:
        deadline = asyncio.get_running_loop().time() + self._turn_seconds
        succeeded = True
        for workspace_id in await self._files.closed_workspaces(within=CLOSED_PREFIX_LISTED_FOR):
            try:
                succeeded = await self._clean(f"{workspace_id}/", deadline) and succeeded
            except UnavailableError:
                logger.warning("files.list_failed", extra={"workspace_id": str(workspace_id)})
                return False
        return succeeded

    async def _clean(self, prefix: str, deadline: float) -> bool:
        succeeded, after = True, None
        while True:
            spare = self._spare(deadline)
            if spare < 0:
                return False
            page = await self._listing.list_page(
                prefix, after=after, limit=self._page_size, wait=min(spare, STORAGE_WAIT_SECONDS)
            )
            keys = [o.key for o in page if _FILE_NAME.fullmatch(o.key.removeprefix(prefix))]
            recorded = await self._files.recorded_keys(keys)
            for key in keys:
                if key not in recorded:
                    succeeded = await self._delete(key, deadline) and succeeded
            if len(page) < self._page_size:
                return succeeded
            after = page[-1].key

    async def _delete(self, key: str, deadline: float) -> bool:
        spare = self._spare(deadline)
        if spare < 0:
            return False
        try:
            await self._store.delete(key, wait=min(spare, STORAGE_WAIT_SECONDS))
        except UnavailableError:
            logger.warning("files.unrecorded_delete_failed")
            return False
        logger.info("files.unrecorded_deleted")
        return True

    def _spare(self, deadline: float) -> float:
        return deadline - asyncio.get_running_loop().time() - self._call_seconds
