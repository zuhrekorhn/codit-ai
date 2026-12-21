"""Yarıda kalmış işlerin süpürülmesi (SCHEMA.md, "Süpürme"). Worker dakikada bir çalıştırır.

İki ayrı döngüdür. billing yavaşlarsa yarıda kalan görsellerin süpürmesi aksamaz, depo
yavaşlarsa rezervlerin iptali aksamaz. İkisinde de iş önce kapanır ve commit edilir, billing
iptali ve nesne silme ondan sonra gider. Böylece kapanmamış bir işin rezervi ya da nesnesi
hiçbir zaman silinmez.
"""

import asyncio
import logging
import uuid
from datetime import timedelta

from media_jobs_service.ports.file_store import FileStore
from media_jobs_service.ports.reservations import Reservations
from media_jobs_service.ports.stale_jobs import StaleJobs
from media_jobs_service.ports.unavailable import UnavailableError

logger = logging.getLogger(__name__)

# createJob en geç ~25 sn'de biter, chat de iş açılınca hemen startJob'u çağırır.
NOT_STARTED_AFTER = timedelta(minutes=2)
# Görev en geç ~285. saniyede biter. Süpürme çalışan bir görevi yakalamasın.
INTERRUPTED_AFTER = timedelta(minutes=6)
# Bir turda kapanan en fazla iş. Açık iş sınırı zaten 50.
BATCH = 50
# Bir turun süresi. run_every'nin sınırı (TURN_SECONDS + pay) bundan uzundur, böylece tur kendi
# kalan işini log'a yazıp biter, dışarıdan kesilmez.
TURN_SECONDS = 45.0
# Depo çağrısı için yer bekleme süresi.
STORAGE_WAIT_SECONDS = 2.0


class SweepUnstarted:
    """Başlamamış işleri not_started ile kapatır, sonra rezervlerini iptal eder."""

    def __init__(
        self, jobs: StaleJobs, reservations: Reservations, *, turn_seconds: float = TURN_SECONDS
    ) -> None:
        self._jobs = jobs
        self._reservations = reservations
        self._turn_seconds = turn_seconds

    async def __call__(self) -> bool:
        deadline = asyncio.get_running_loop().time() + self._turn_seconds
        closed = await self._jobs.close_unstarted(older_than=NOT_STARTED_AFTER, limit=BATCH)
        if closed:
            logger.info(
                "media.jobs_swept", extra={"error_code": "not_started", "count": len(closed)}
            )
        # reserving işin rezervi billing'de açılmış olabilir, iptal ona da gider. İptal
        # idempotent, olmayan rezervin iptali de başarıdır.
        failed = [job_id for job_id in closed if not await self._cancel(job_id, deadline)]
        return not failed

    async def _cancel(self, job_id: uuid.UUID, deadline: float) -> bool:
        try:
            async with asyncio.timeout_at(deadline):
                await self._reservations.cancel(job_id)
        except (UnavailableError, TimeoutError):
            # Rezerv billing'de süresi dolunca düşer. #355'ten sonra media.failed olayı da kapatır.
            logger.warning("media.reservation_cancel_failed", extra={"job_id": str(job_id)})
            return False
        return True


class SweepInterrupted:
    """Görseli üretilirken süreci kapanan işleri interrupted ile kapatır, sonra nesnelerini
    siler. Nesne hiç yazılmamış olabilir, olmayan nesneyi silmek başarıdır.

    call_seconds bir depo çağrısının en kötü süresidir. Silme ancak tura o kadar süre kaldıysa
    başlar. Başlamış bir depo çağrısı iptal edilemez, böylece tur ve kapanış süresinde biter.
    """

    def __init__(
        self,
        jobs: StaleJobs,
        files: FileStore,
        *,
        call_seconds: float,
        turn_seconds: float = TURN_SECONDS,
    ) -> None:
        self._jobs = jobs
        self._files = files
        self._call_seconds = call_seconds
        self._turn_seconds = turn_seconds

    async def __call__(self) -> bool:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._turn_seconds
        closed = await self._jobs.close_interrupted(older_than=INTERRUPTED_AFTER, limit=BATCH)
        if closed:
            logger.info(
                "media.jobs_swept", extra={"error_code": "interrupted", "count": len(closed)}
            )
        succeeded = True
        for job in closed:
            spare = deadline - loop.time() - self._call_seconds
            try:
                if spare < 0:
                    raise UnavailableError("storage")
                await self._files.delete(job.object_key, wait=min(spare, STORAGE_WAIT_SECONDS))
            except UnavailableError:
                # Nesne kalırsa sahipsiz nesne kontrolü (#356) siler. Satırda anahtar hiç
                # yazılmadığı için nesne zaten açılamaz.
                logger.warning("files.delete_failed", extra={"job_id": str(job.job_id)})
                succeeded = False
        return succeeded
