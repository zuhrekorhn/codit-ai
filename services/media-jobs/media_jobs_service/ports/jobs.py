"""İş satırlarının saklanması. Gerçek hali adapters/sql_jobs.py'de.

Aynı message_id için iş açma ve iptal aynı kilidi alır (SCHEMA.md). Kilit 2 saniyede
alınamazsa, sorgu 5 saniyeyi geçerse ya da havuzda bağlantı yoksa UnavailableError çıkar.
"""

import uuid
from dataclasses import dataclass
from typing import Literal, Protocol

from media_jobs_service.domain.job import Job, JobRequest
from media_jobs_service.ports.media_costs import MediaCost


class Cancelled:
    """message_id için iptal izi var: chat işi açılmadan iptal etti."""


@dataclass(frozen=True)
class Opened:
    job: Job
    # False ise aynı message_id için iş zaten vardı, bu istek satır yazmadı.
    created: bool


@dataclass(frozen=True)
class CancelResult:
    """traced: iş yoktu, iptal izi bırakıldı. closed: iş bu iptalle kapandı. not_started: iş
    zaten başlamadan kapanmıştı. finished: iş başka bir sonuçla bitmişti. running: iş
    başladı, iptal edilemez."""

    state: Literal["traced", "closed", "not_started", "finished", "running"]
    job_id: uuid.UUID | None


class Jobs(Protocol):
    async def find(self, message_id: uuid.UUID) -> Job | Cancelled | None:
        """Kilitsiz okur."""
        ...

    async def count_open(self) -> int:
        """reserving, reserved ve running işlerin sayısı. Aynı anda açılan işler sayılmamış
        olabilir, sayı yaklaşıktır."""
        ...

    async def open_reserving(
        self, request: JobRequest, cost: MediaCost, max_duration_seconds: int
    ) -> Opened | Cancelled:
        """Kilit altında iptal izine ve var olan işe bakar. İkisi de yoksa işi reserving
        durumunda yazar. Var olan iş olduğu gibi döner, gövdesini çağıran karşılaştırır."""
        ...

    async def mark_reserved(self, job_id: uuid.UUID, reservation_id: uuid.UUID) -> Job | None:
        """İş hâlâ reserving ise reserved yapar. Başka biri kapattıysa ya da sildiyse None."""
        ...

    async def mark_running(self, job_id: uuid.UUID) -> Job | None:
        """İş hâlâ reserved ise running yapar. Başlangıç zamanı ve dosyanın kimliği aynı
        UPDATE'te yazılır. Başka biri başlattıysa ya da kapattıysa None."""
        ...

    async def delete_reserving(self, job_id: uuid.UUID) -> None:
        """billing yer vermediyse işi siler. İş reserving değilse dokunmaz."""
        ...

    async def read_locked(self, job_id: uuid.UUID, message_id: uuid.UUID) -> Job | None:
        """İşi message_id'nin kilidi altında kimliğiyle okur. Aynı message_id için sonradan
        açılan başka bir iş dönmez."""
        ...

    async def cancel_unstarted(self, message_id: uuid.UUID) -> CancelResult:
        """Kilit altında: iş yoksa iptal izi bırakır, reserving ya da reserved ise işi
        failed (not_started) yapar ve media.failed'i aynı transaction'da yazar. billing'e
        gitmez, rezervi çağıran commit'ten sonra iptal eder."""
        ...

    async def file_ids(self, job_id: uuid.UUID) -> list[uuid.UUID]:
        """İşin silinmemiş dosyaları."""
        ...
