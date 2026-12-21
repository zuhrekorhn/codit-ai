"""Süreçteki bütün görsel görevleri: aynı anda kaç tane çalıştığı ve kapanış (ADR 0011).

Sınır süreç başınadır (media-jobs.yaml, startJob). Kapanışta sağlayıcıyı bekleyen görevler hemen
kesilir ve interrupted olarak kaydedilir. Kayda başlamış görevler beklenir. Süre dolunca kalanlar
iptal edilir ve hiçbir şey yazılmaz: o işleri süpürme 6 dakika sonra kapatır.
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
        # Kapanış başladıysa kayıtların bitmesi gereken an.
        self._until: float | None = None
        self._released = asyncio.Event()

    @property
    def running(self) -> int:
        return len(self._running)

    def acquire(self) -> Slot:
        """İş running yapılmadan önce çağrılır. Yer yoksa TooManyImagesError verir."""
        if self._until is not None or self._slots >= self._limits.max_running:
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
        """Görevleri keser, kayıtlarını bekler, yetişmeyenleri iptal eder."""
        loop = asyncio.get_running_loop()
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
