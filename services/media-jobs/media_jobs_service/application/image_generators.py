"""Süreçteki bütün görsel görevleri: aynı anda kaç tane çalıştığı ve kapanış (ADR 0011).

Sınır süreç başınadır (media-jobs.yaml, startJob). Kapanış başlayınca yeni görsel alınmaz.
Sağlayıcıyı bekleyen görevlere en çok shutdown_provider kadar süre tanınır: görseli gelen normal
kaydedilir. Süre dolunca hâlâ bekleyenler kesilir ve interrupted olarak kaydedilir. Kayda başlamış
görevler shutdown_save kadar beklenir. Süre dolunca kalanlar iptal edilir ve hiçbir şey yazılmaz:
o işleri süpürme 6 dakika sonra kapatır. Kapanıştan sonra başlayan görev sağlayıcıyı çağırmaz.
"""

import asyncio
import contextlib
import logging
from collections.abc import Callable

from media_jobs_service.application.image_generation import (
    GenerationParts,
    GeneratorLimits,
    ImageGeneration,
)
from media_jobs_service.domain.job import Job

logger = logging.getLogger(__name__)


class TooManyImagesError(Exception):
    """Bu süreç daha fazla görsel üretemez ya da kapanıyor. startJob 503 döner, iş reserved
    kalır."""


class Slot:
    """Tek bir görsel için ayrılan yer."""

    def __init__(self, release: Callable[[], None]) -> None:
        self._release: Callable[[], None] | None = release

    def release(self) -> None:
        """Yeri geri verir. İkinci çağrı bir şey yapmaz."""
        release, self._release = self._release, None
        if release is not None:
            release()


class ImageGenerators:
    """Uygulama açılırken bir kez kurulur."""

    def __init__(self, parts: GenerationParts, limits: GeneratorLimits | None = None) -> None:
        self._parts = parts
        self._limits = limits or GeneratorLimits()
        self._slots = 0
        self._running: dict[asyncio.Task[None], ImageGeneration] = {}
        # Kapanış başladı: yeni yer verilmez.
        self._closing = False
        # Kapanış başladıysa kayıtların en geç bitmesi gereken an.
        self._until: float | None = None
        self._released = asyncio.Event()

    @property
    def running(self) -> int:
        return len(self._running)

    def acquire(self) -> Slot:
        """İş running yapılmadan önce çağrılır. Yer yoksa TooManyImagesError verir."""
        if self._closing or self._slots >= self._limits.max_running:
            raise TooManyImagesError
        self._slots += 1
        return Slot(self._release)

    def _release(self) -> None:
        self._slots -= 1
        self._released.set()

    def start(self, slot: Slot, job: Job, prompt: str) -> None:
        """Görevi başlatır ve hemen döner. Yeri görev bitince geri verir.

        İş running yazıldıktan sonra çağrılır. Kapanış bu arada başladıysa görev yine başlar ve
        hemen kesilir, iş interrupted olarak kapanır.
        """
        generation = ImageGeneration(self._parts, self._limits, job, prompt)
        if self._until is not None:
            generation.interrupt(self._until)
        task = asyncio.create_task(generation.run(), name=f"image-{job.id}")
        # Sözlük görevi canlı da tutar. asyncio göreve yalnızca zayıf referans tutar.
        self._running[task] = generation

        def finished(task: asyncio.Task[None]) -> None:
            del self._running[task]
            slot.release()
            if not task.cancelled() and (error := task.exception()) is not None:
                # run() hata fırlatmaz. Buraya gelen hata bir programlama hatasıdır.
                extra = {"job_id": str(job.id), "error": type(error).__name__}
                logger.error("media.task_failed", extra=extra)

        task.add_done_callback(finished)

    async def shutdown(self) -> None:
        """Sağlayıcıyı bekleyenlere kısa bir süre tanır, sonra görevleri keser, kayıtlarını
        bekler, yetişmeyenleri iptal eder."""
        loop = asyncio.get_running_loop()
        self._closing = True
        # Pencere sürerken başlayan görevler de en geç bu ana kadar biter.
        self._until = loop.time() + self._limits.shutdown_provider + self._limits.shutdown_save
        await self._wait_for_provider()
        until = self._until = loop.time() + self._limits.shutdown_save
        if self._running:
            logger.warning("media.interrupted_by_shutdown", extra={"count": len(self._running)})
        for generation in self._running.values():
            generation.interrupt(until)
        # Yeri alınmış ama görevi henüz başlamamış işler de beklenir: startJob işi running
        # yazıyor olabilir, görev kapanış başladıktan sonra başlar.
        while self._slots and (left := until - loop.time()) > 0:
            self._released.clear()
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(left):
                    await self._released.wait()
        late = list(self._running)
        if late:
            logger.warning("media.cancelled_by_shutdown", extra={"count": len(late)})
            for task in late:
                task.cancel()
            await asyncio.wait(late, timeout=self._limits.shutdown_cancel)

    async def _wait_for_provider(self) -> None:
        """Sağlayıcıyı bekleyen görev varsa en çok shutdown_provider kadar bekler. Görev yoksa
        hemen döner, boş servis kapanışta beklemez."""
        waiting = [
            asyncio.create_task(generation.provider_done.wait())
            for generation in self._running.values()
            if not generation.provider_done.is_set()
        ]
        if not waiting:
            return
        logger.info("media.waiting_for_provider", extra={"count": len(waiting)})
        _, pending = await asyncio.wait(waiting, timeout=self._limits.shutdown_provider)
        for task in pending:
            task.cancel()
