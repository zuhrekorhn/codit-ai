"""Bekçi: olayı gelmeyen görsel cevabını kapatır (ADR 0011, "Görsel cevabı").

Görselin son durumunu media-jobs belirler ve media.* olayıyla bildirir. Olay ölü mektup kuyruğuna
düşerse ya da kaybolursa mesaj bekler, sohbette yeni mesaj yazılamaz. Bekçi işin durumunu
media-jobs'a sorar ve yalnızca bitmiş işin sonucunu yazar. Kendisi bir sonuç uydurmaz.
"""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from chat_service.ports.answers import StorageUnavailableError
from chat_service.ports.media_conversations import MediaJobsUnavailableError
from chat_service.ports.media_jobs import ImageResult, MediaJob, MediaJobs, WaitingImages

logger = logging.getLogger(__name__)

# Görsel çoğunlukla 10 saniyede biter ve olay hemen gelir. Bekçi olayın biraz gecikmesine izin
# verir. İş hâlâ sürüyorsa yazmadığı için bu süreyi kısa tutmanın zararı yok, arayüz de mesajı
# 10 dakika bekliyor.
WAITING_AFTER = timedelta(minutes=3)
# media-jobs her işi en geç 2 + 6 dakika ve bir süpürme aralığında bitirir. Bundan uzun süren iş
# media-jobs'un süpürme görevinin çalışmadığını gösterir.
STUCK_AFTER = timedelta(minutes=10)


class CloseWaitingImages:
    def __init__(
        self, images: WaitingImages, jobs: MediaJobs, *, now: Callable[[], datetime]
    ) -> None:
        self._images = images
        self._jobs = jobs
        self._now = now

    async def __call__(self) -> int:
        """Bitmiş işlerin sonucunu yazar, kaçını kapattığını döner."""
        closed = 0
        for image in await self._images.find_waiting(WAITING_AFTER):
            context = {"message_id": str(image.id)}
            try:
                job = await self._jobs.by_message(image.id)
            except MediaJobsUnavailableError:
                # Biri cevap vermediyse diğerleri de vermez. Bir sonraki tur yine sorar.
                logger.warning("chat.media_jobs_unreachable", extra=context)
                break
            result = _result(job)
            if result is None:
                if self._now() - image.created_at > STUCK_AFTER:
                    logger.warning("chat.media_answer_stuck", extra=context)
                continue
            try:
                if await self._images.close(image.id, image.job_id, result):
                    closed += 1
                    # Olayın gelmediğinin tek işareti budur, sayısı izlenir.
                    logger.warning("chat.media_closed_by_watchdog", extra=context)
            except StorageUnavailableError:
                raise
            except Exception:
                # Kapatılamayan tek bir cevap diğerlerini bekletmesin.
                logger.exception("chat.media_not_closed", extra=context)
        return closed


def _result(job: MediaJob | None) -> ImageResult | None:
    """İşin son durumu. İş sürüyorsa None.

    İş yoksa chat iş açmadan önce çöktü ya da iş iptal edildi. İptal izi işin başlamasını
    engellediği için bu iş sonradan bitemez.
    """
    if job is None:
        return ImageResult("failed", "not_started", (), None)
    if job.status == "completed":
        return ImageResult("completed", None, job.file_ids, job.finished_at)
    if job.status == "failed":
        return ImageResult("failed", job.error_code, (), job.finished_at)
    return None
