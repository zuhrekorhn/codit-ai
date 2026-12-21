"""media-jobs'taki görsel işinin durumu (getJobByMessage) ve bekleyen görsel mesajları.

Görselin son durumunu media-jobs belirler, chat bunu media.* olayından öğrenir. Olay gelmezse
bekçi işin durumunu sorar ve mesajı kendisi kapatır (ADR 0011, "Görsel cevabı").
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol

JobStatus = Literal["reserving", "reserved", "running", "completed", "failed"]


@dataclass(frozen=True)
class MediaJob:
    status: JobStatus
    # Yalnızca failed işte dolu.
    error_code: str | None
    # Yalnızca completed işte dolu, sırasıyla.
    file_ids: tuple[uuid.UUID, ...]
    finished_at: datetime | None


class MediaJobs(Protocol):
    async def by_message(self, message_id: uuid.UUID) -> MediaJob | None:
        """Cevabın işi. İş hiç açılmadıysa ya da iptal iziyse None.

        media-jobs cevap vermezse MediaJobsUnavailableError verir.
        """
        ...


@dataclass(frozen=True)
class WaitingImage:
    """Uzun süredir bekleyen görsel cevabı."""

    id: uuid.UUID
    job_id: uuid.UUID
    created_at: datetime


@dataclass(frozen=True)
class ImageResult:
    """Görsel cevabının son durumu. completed_at None ise veritabanının saati yazılır."""

    status: Literal["completed", "failed"]
    error_code: str | None
    file_ids: tuple[uuid.UUID, ...]
    completed_at: datetime | None


class WaitingImages(Protocol):
    async def find_waiting(self, older_than: timedelta) -> Sequence[WaitingImage]:
        """En eskiden başlayarak bir turluk bekleyen görsel. Kalanlar sonraki turda gelir."""
        ...

    async def close(self, answer_id: uuid.UUID, job_id: uuid.UUID, result: ImageResult) -> bool:
        """Mesaj hâlâ bekliyorsa son durumu ve dosyaları yazar. Kapatmadıysa False döner."""
        ...
