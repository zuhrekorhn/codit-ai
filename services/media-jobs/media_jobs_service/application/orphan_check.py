"""Depoda kaydı olmayan nesnelerin günlük kontrolü (ADR 0016, "Sahipsiz nesne").

Asıl yol veritabanıdır. Bu kontrol yalnızca gözden kaçanı bulur: satırı hiç yazılmamış ya da
silme sırasında depoya ulaşılamadığı için geride kalmış nesneler. Versioning olmadan geri alınamayan
tek toplu silme yolu bu, bu yüzden freni var. Kaydı olmayan nesnenin anahtarı hiç kaydedilmediği
için açılamaz, acele etmeye gerek yoktur.
"""

import asyncio
import logging
import re
from collections.abc import Callable
from datetime import datetime, timedelta

from media_jobs_service.application.sweeps import STORAGE_WAIT_SECONDS, TURN_SECONDS
from media_jobs_service.ports.file_store import FileStore
from media_jobs_service.ports.stored_objects import ObjectListing, OrphanRows
from media_jobs_service.ports.unavailable import UnavailableError

logger = logging.getLogger(__name__)

ORPHAN_CHECK_EVERY = timedelta(days=1)
# Daha yeni nesnenin satırı henüz yazılıyor olabilir. 24 saat süren bir iş olamaz.
ORPHAN_AFTER = timedelta(hours=24)
# Bir turda silinen en fazla nesne. Kalanı ertesi gün silinir.
MAX_DELETES = 1000
# Adayların bu oranından fazlası kayıtsızsa veritabanı yanlış olabilir, tur durur.
MAX_ORPHAN_SHARE = 0.5
# Oran ancak bu kadar adayla anlam taşır.
MIN_CANDIDATES_FOR_SHARE = 10
PAGE_SIZE = 1000
_UUID = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_OBJECT_KEY = re.compile(f"{_UUID}/{_UUID}")


class _OutOfTimeError(Exception):
    """Turda depo çağrısına yetecek süre kalmadı."""


class FindOrphanObjects:
    """delete kapalıyken yalnızca sayar ve log'a yazar. Ayar: MEDIA_JOBS_DELETE_ORPHANS."""

    def __init__(
        self,
        rows: OrphanRows,
        listing: ObjectListing,
        store: FileStore,
        *,
        delete: bool,
        now: Callable[[], datetime],
        call_seconds: float,
        turn_seconds: float = TURN_SECONDS,
        page_size: int = PAGE_SIZE,
        max_deletes: int = MAX_DELETES,
    ) -> None:
        self._rows = rows
        self._listing = listing
        self._store = store
        self._delete = delete
        self._now = now
        self._call_seconds = call_seconds
        self._turn_seconds = turn_seconds
        self._page_size = page_size
        self._max_deletes = max_deletes

    async def __call__(self) -> bool:
        deadline = asyncio.get_running_loop().time() + self._turn_seconds
        try:
            candidates, orphans, chosen = await self._find(deadline)
        except _OutOfTimeError:
            logger.warning("files.orphan_check_incomplete")
            return False
        except UnavailableError:
            logger.warning("files.orphan_list_failed")
            return False
        if reason := await self._brake(candidates, orphans):
            logger.error(
                "files.orphan_check_stopped",
                extra={"reason": reason, "orphans": orphans, "candidates": candidates},
            )
            return True
        logger.info("files.orphans_found", extra={"orphans": orphans, "candidates": candidates})
        if not self._delete:
            return True
        return await self._delete_all(chosen, deadline)

    async def _find(self, deadline: float) -> tuple[int, int, list[str]]:
        cutoff = self._now() - ORPHAN_AFTER
        candidates, orphans, after = 0, 0, None
        chosen: list[str] = []
        while True:
            page = await self._listing.list_page(
                "", after=after, limit=self._page_size, wait=self._wait(deadline)
            )
            keys = [o.key for o in page if _OBJECT_KEY.fullmatch(o.key) and o.modified_at < cutoff]
            recorded = await self._rows.recorded_keys(keys)
            missing = [key for key in keys if key not in recorded]
            candidates, orphans = candidates + len(keys), orphans + len(missing)
            chosen += missing[: self._max_deletes - len(chosen)]
            if len(page) < self._page_size:
                return candidates, orphans, chosen
            after = page[-1].key

    async def _brake(self, candidates: int, orphans: int) -> str | None:
        if candidates and not await self._rows.has_files():
            return "empty_database"
        share_counts = candidates >= MIN_CANDIDATES_FOR_SHARE
        if share_counts and orphans > candidates * MAX_ORPHAN_SHARE:
            return "too_many_orphans"
        return None

    async def _delete_all(self, keys: list[str], deadline: float) -> bool:
        deleted = 0
        try:
            for key in keys:
                await self._store.delete(key, wait=self._wait(deadline))
                deleted += 1
        except (_OutOfTimeError, UnavailableError):
            return False
        finally:
            logger.info("files.orphans_deleted", extra={"count": deleted})
        return True

    def _wait(self, deadline: float) -> float:
        spare = deadline - asyncio.get_running_loop().time() - self._call_seconds
        if spare < 0:
            raise _OutOfTimeError
        return min(spare, STORAGE_WAIT_SECONDS)
