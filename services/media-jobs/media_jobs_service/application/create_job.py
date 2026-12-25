"""createJob: görsel için yer ayırır, işi açar (media-jobs.yaml).

Sıra: var olan işe kilitsiz bakılır, genel sınır, model'den fiyat, kilit altında satır
(reserving), billing'den yer, reserved. Her adım kendi transaction'ında ve tekrarı zararsız.
Süre dolarsa 503 döner: satır reserving kalır, chat aynı gövdeyle tekrarlar ya da iptal
eder, yoksa süpürme 2 dakika sonra kapatır.
"""

import asyncio
import logging
import uuid
from dataclasses import dataclass

from media_jobs_service.application.errors import JobCancelledError, JobConflictError
from media_jobs_service.application.read_job import JobView, view
from media_jobs_service.domain.job import MAX_DURATION_SECONDS, Job, JobRequest
from media_jobs_service.ports.jobs import Cancelled, Jobs
from media_jobs_service.ports.media_costs import MediaCosts
from media_jobs_service.ports.reservations import (
    CreditRefusedError,
    ReservationCancelledError,
    Reservations,
    WorkspaceClosedError,
)
from media_jobs_service.ports.unavailable import UnavailableError

logger = logging.getLogger(__name__)

# model ve billing çağrıları birlikte bu kadar sürebilir. Bütün istek bunun üstüne
# veritabanı payıyla en fazla TOTAL_SECONDS sürer. chat 30 sn'de vazgeçer (media-jobs.yaml).
NETWORK_SECONDS = 20.0
TOTAL_SECONDS = 25.0
# Rezervini kaybeden işin iptali. Ortak sürenin dışında kendi süresiyle gider.
CANCEL_SECONDS = 2.0


@dataclass(frozen=True)
class CreatedJob:
    view: JobView
    # Bu istek işi açtıysa 201, aynı istek için iş zaten varsa 200 döner.
    created: bool


@dataclass(frozen=True)
class Limits:
    max_open_jobs: int
    network_seconds: float = NETWORK_SECONDS
    total_seconds: float = TOTAL_SECONDS
    cancel_seconds: float = CANCEL_SECONDS


class CreateJob:
    def __init__(
        self, jobs: Jobs, costs: MediaCosts, reservations: Reservations, limits: Limits
    ) -> None:
        self._jobs = jobs
        self._costs = costs
        self._reservations = reservations
        self._limits = limits

    async def __call__(self, request: JobRequest) -> CreatedJob:
        started = asyncio.get_running_loop().time()
        # Rezervini kaybeden işler. İptalleri ortak süre dolsa da gönderilir.
        lost: list[uuid.UUID] = []
        try:
            async with asyncio.timeout_at(started + self._limits.total_seconds):
                return await self._create(request, started + self._limits.network_seconds, lost)
        except TimeoutError:
            logger.warning("media.create_timed_out")
            raise UnavailableError("deadline") from None
        finally:
            for job_id in lost:
                await self._cancel(job_id)

    async def _create(
        self, request: JobRequest, network_deadline: float, lost: list[uuid.UUID]
    ) -> CreatedJob:
        # Tekrar gelen istek genel sınıra takılmasın diye var olan iş önce aranır.
        found = await self._jobs.find(request.message_id)
        if isinstance(found, Cancelled):
            raise JobCancelledError
        if found is not None:
            return await self._again(request, found, network_deadline, lost)
        open_jobs = await self._jobs.count_open()
        if open_jobs >= self._limits.max_open_jobs:
            logger.warning("media.open_jobs_full", extra={"open_jobs": open_jobs})
            raise UnavailableError("open_jobs")
        async with asyncio.timeout_at(network_deadline):
            cost = await self._costs.estimate(
                request.model_id,
                request.options,
                request.prompt_bytes,
                request.conversation_id,
            )
        opened = await self._jobs.open_reserving(request, cost, MAX_DURATION_SECONDS)
        if isinstance(opened, Cancelled):
            raise JobCancelledError
        if not opened.created:
            # Kilit beklenirken aynı istek işi açtı.
            return await self._again(request, opened.job, network_deadline, lost)
        return await self._reserve(opened.job, network_deadline, lost, created=True)

    async def _again(
        self, request: JobRequest, job: Job, network_deadline: float, lost: list[uuid.UUID]
    ) -> CreatedJob:
        if not request.matches(job):
            raise JobConflictError
        if job.status != "reserving":
            # Kapanmış da olabilir. İşin son hali döner.
            return CreatedJob(await view(self._jobs, job), created=False)
        # billing tekrarı (media, job_id) anahtarından tanır, saklanan değerlerle gidilir.
        return await self._reserve(job, network_deadline, lost, created=False)

    async def _reserve(
        self, job: Job, network_deadline: float, lost: list[uuid.UUID], *, created: bool
    ) -> CreatedJob:
        try:
            async with asyncio.timeout_at(network_deadline):
                reservation_id = await self._reservations.reserve(
                    job.id, job.workspace_id, job.price.estimated_cost, job.max_duration_seconds
                )
        except (CreditRefusedError, WorkspaceClosedError):
            # Reddedilen istek satır bırakmaz (media-jobs.yaml, "Değişmez kural").
            await self._jobs.delete_reserving(job.id)
            raise
        except ReservationCancelledError:
            return await self._cancelled_by_other(job)
        reserved = await self._jobs.mark_reserved(job.id, reservation_id)
        if reserved is not None:
            return CreatedJob(JobView(reserved, []), created=created)
        return await self._lost_race(job, reservation_id, lost, created=created)

    async def _cancelled_by_other(self, job: Job) -> CreatedJob:
        """Rezervi iptal eden taraf işi önce kapatır (cancelJob ve süpürme). İş kapalıdır."""
        current = await self._jobs.read_locked(job.id, job.message_id)
        if current is None or current.is_open:
            logger.error("media.reservation_cancelled_for_open_job", extra={"job_id": str(job.id)})
            raise UnavailableError("billing")
        return CreatedJob(await view(self._jobs, current), created=False)

    async def _lost_race(
        self, job: Job, reservation_id: uuid.UUID, lost: list[uuid.UUID], *, created: bool
    ) -> CreatedJob:
        """İş reserved yapılamadı: bu arada kapandı ya da silindi (SCHEMA.md, createJob)."""
        current = await self._jobs.read_locked(job.id, job.message_id)
        if current is None:
            # Aynı anda gelen 402 ya da workspace_closed sildi. Ayrılan yer geri verilir.
            lost.append(job.id)
            raise UnavailableError("job")
        if current.reservation_id is None:
            # Rezervi gelmeden kapandı (not_started). İptal zararsız, tekrarı tanınır.
            lost.append(job.id)
        elif current.reservation_id != reservation_id:
            # Doğal anahtar aynı olduğu için olmamalı.
            logger.error("media.reservation_mismatch", extra={"job_id": str(job.id)})
            raise UnavailableError("billing")
        # Aynı anda gelen tekrar reserved yazdı. Satırı bu istek açtıysa 201 yine bunundur.
        # Bu arada kapandıysa işin son hali 200 ile döner.
        return CreatedJob(await view(self._jobs, current), created=created and current.is_open)

    async def _cancel(self, job_id: uuid.UUID) -> None:
        try:
            async with asyncio.timeout(self._limits.cancel_seconds):
                await self._reservations.cancel(job_id)
        except (UnavailableError, TimeoutError):
            # Ayrılan yer rezervin süresi dolunca serbest kalır.
            logger.warning("media.reservation_cancel_failed", extra={"job_id": str(job_id)})
