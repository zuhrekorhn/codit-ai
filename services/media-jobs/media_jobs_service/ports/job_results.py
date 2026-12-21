"""Başlamış bir işin sonucunun yazılması (SCHEMA.md, "İşin kapanması").

Gerçek hali adapters/sql_job_results.py'de. Veritabanına ulaşılamazsa ya da deneme süresini
aşarsa UnavailableError("postgres") çıkar, çağıran yeniden dener. Kural ihlali tekrar denenmez.
"""

import uuid
from dataclasses import dataclass
from typing import Literal, Protocol

from media_jobs_service.domain.amounts import Amounts
from media_jobs_service.domain.image_file import ContentType
from media_jobs_service.domain.job import ErrorCode, Job


@dataclass(frozen=True, repr=False)
class NewFile:
    """Depoya yazılmış, satırı henüz olmayan dosya."""

    id: uuid.UUID
    object_key: str
    content_type: ContentType
    size_bytes: int
    width: int
    height: int
    key_encrypted: bytes
    master_key_id: str


class ResultRejectedError(Exception):
    """Veritabanı sonucu kabul etmedi: bir CHECK ya da benzersizlik kuralı. Tekrar denenmez."""


# saved: iş bu dosyayla completed. Önceki denemenin commit'i de olabilir, olay tektir.
# closed: iş başka bir sonuçla kapanmış (süpürme), dosyanın satırı yazılmadı.
Completed = Literal["saved", "closed"]
# failed: iş bu hatayla kapandı. closed: başka biri failed yapmış.
# completed: önceki bir kaydın commit'i olmuş, iş tamamlandı. Dosya silinmez.
Failed = Literal["failed", "closed", "completed"]


class JobResults(Protocol):
    async def complete(self, job: Job, file: NewFile, amounts: Amounts) -> Completed:
        """İş running ise completed yapar, dosyanın satırını ve media.completed'ı aynı
        transaction'da yazar."""
        ...

    async def fail(self, job: Job, code: ErrorCode, amounts: Amounts) -> Failed:
        """İş running ise failed yapar ve media.failed'i aynı transaction'da yazar."""
        ...
