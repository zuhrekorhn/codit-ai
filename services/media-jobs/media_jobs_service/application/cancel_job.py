"""cancelJob: başlamamış işi kapatır, ayrılan yeri geri verir (media-jobs.yaml).

Sıra önce veritabanı, sonra billing. Önce billing iptal edilseydi aynı anda gelen startJob işi
running yapabilir ve görsel rezervsiz üretilirdi. Koşullu yazma kazananı seçer.
"""

import uuid

from media_jobs_service.application.errors import JobStartedError
from media_jobs_service.ports.jobs import Jobs
from media_jobs_service.ports.reservations import Reservations


class CancelJob:
    def __init__(self, jobs: Jobs, reservations: Reservations) -> None:
        self._jobs = jobs
        self._reservations = reservations

    async def __call__(self, message_id: uuid.UUID) -> None:
        """billing'e ulaşılamazsa UnavailableError verir. İş yine kapanmıştır, tekrar zararsız:
        tekrar gelen istek not_started işi görüp iptali yeniden gönderir."""
        result = await self._jobs.cancel_unstarted(message_id)
        if result.state == "running":
            raise JobStartedError
        if result.state in ("closed", "not_started") and result.job_id is not None:
            await self._reservations.cancel(result.job_id)
