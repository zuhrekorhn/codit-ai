"""startJob: istek metnini alır, görseli üretmeye başlar (media-jobs.yaml).

Sıra: iş okunur, metin denetlenir, süreçte yer alınır, model'e bakılır, iş running yazılır,
görev başlar. İş running yazılmadan önceki her adım geri alınabilir: yer bırakılır, iş reserved
kalır. running yazmak koşulludur. Aynı anda gelen iki startJob'dan ya da startJob ile cancelJob ya
da süpürmeden yalnızca biri kazanır.
"""

import asyncio
import logging
import uuid

from media_jobs_service.application.errors import JobClosedError, JobNotFoundError
from media_jobs_service.application.image_generators import ImageGenerators
from media_jobs_service.application.read_job import JobView
from media_jobs_service.domain.job import Job
from media_jobs_service.domain.prompt import check_prompt
from media_jobs_service.ports.jobs import Cancelled, Jobs
from media_jobs_service.ports.media_costs import MediaCosts, ModelNotAvailableError
from media_jobs_service.ports.reservations import Reservations
from media_jobs_service.ports.unavailable import UnavailableError

logger = logging.getLogger(__name__)

# Model'e bir kez, kısa süreyle bakılır. Cevap gelmezse görsel yine başlar: rezerv alınmış,
# model az önce iş açılırken kullanılabilir durumdaydı.
MODEL_CHECK_SECONDS = 2.0


class StartJob:
    def __init__(
        self,
        jobs: Jobs,
        costs: MediaCosts,
        reservations: Reservations,
        generators: ImageGenerators,
        *,
        model_check_seconds: float = MODEL_CHECK_SECONDS,
    ) -> None:
        self._jobs = jobs
        self._costs = costs
        self._reservations = reservations
        self._generators = generators
        self._model_check_seconds = model_check_seconds

    async def __call__(self, message_id: uuid.UUID, prompt: str) -> tuple[JobView, bool]:
        """İşin hali ve görevin bu istekle başlayıp başlamadığı.

        JobNotFoundError, JobClosedError, PromptRejectedError, TooManyImagesError ya da
        UnavailableError verebilir.
        """
        job = await self._find(message_id)
        if job.status == "running":
            return JobView(job, []), False
        if job.status == "reserving":
            # billing'in cevabı henüz gelmedi. chat tekrar dener.
            raise UnavailableError("billing")
        if job.status != "reserved":
            raise JobClosedError
        check_prompt(prompt, job.prompt_bytes)
        slot = self._generators.acquire()
        started = False
        try:
            if not await self._model_available(job):
                return await self._close_unavailable(job)
            running = await self._jobs.mark_running(job.id)
            if running is None:
                return await self._after_lost_race(message_id)
            self._generators.start(slot, running, prompt)
            started = True
        finally:
            # Görev başladıysa yeri o bırakır.
            if not started:
                slot.release()
        logger.info("media.started", extra={"job_id": str(running.id)})
        return JobView(running, []), True

    async def _find(self, message_id: uuid.UUID) -> Job:
        found = await self._jobs.find(message_id)
        if found is None or isinstance(found, Cancelled):
            raise JobNotFoundError
        return found

    async def _model_available(self, job: Job) -> bool:
        try:
            async with asyncio.timeout(self._model_check_seconds):
                await self._costs.estimate(job.model_id, job.options, None)
        except ModelNotAvailableError:
            return False
        except (UnavailableError, TimeoutError):
            logger.warning("media.model_check_skipped", extra={"job_id": str(job.id)})
        return True

    async def _close_unavailable(self, job: Job) -> tuple[JobView, bool]:
        """Model rezervden sonra pasifleşti. İş not_started olarak kapanır, rezerv iptal edilir.
        Sıra cancelJob'unkiyle aynı: önce veritabanı, sonra billing."""
        logger.warning("media.model_gone", extra={"job_id": str(job.id)})
        result = await self._jobs.cancel_unstarted(job.message_id)
        if result.state == "running":
            # Aynı anda gelen başka bir startJob işi başlattı.
            return await self._after_lost_race(job.message_id)
        if result.state in ("closed", "not_started"):
            try:
                await self._reservations.cancel(job.id)
            except UnavailableError:
                # Rezerv süresi dolunca düşer. media.failed(not_started) olayı da yazıldı.
                logger.warning("media.reservation_cancel_failed", extra={"job_id": str(job.id)})
        raise JobClosedError

    async def _after_lost_race(self, message_id: uuid.UUID) -> tuple[JobView, bool]:
        """İş bu istekle running olmadı. Başka bir istek başlattıysa onun hali döner."""
        job = await self._find(message_id)
        if job.status == "running":
            return JobView(job, []), False
        if job.is_open:
            # reserving'e geri dönülmez, reserved iş de yeniden yazılamadıysa veritabanı
            # bir şeyi kaçırdı. chat tekrar dener.
            raise UnavailableError("postgres")
        raise JobClosedError
