"""Yarıda kalmış işler (SCHEMA.md, "Süpürme"). Worker bunları düzenli olarak kapatır.

Gerçek hali adapters/sql_stale_jobs.py'de. İşler kapanıp commit edildikten sonra döner, billing
iptali ve nesne silme ondan sonra yapılır.
"""

import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol


@dataclass(frozen=True)
class InterruptedJob:
    """Görseli üretilirken süreci kapanan iş. Nesnesi depoya yazılmış olabilir."""

    job_id: uuid.UUID
    object_key: str


class StaleJobs(Protocol):
    async def close_unstarted(self, *, older_than: timedelta, limit: int) -> list[uuid.UUID]:
        """Açılalı older_than geçmiş, hiç başlamamış (reserving, reserved) işleri failed
        (not_started) yapar. media.failed aynı transaction'da yazılır."""
        ...

    async def close_interrupted(self, *, older_than: timedelta, limit: int) -> list[InterruptedJob]:
        """Başlayalı older_than geçmiş, hâlâ running olan işleri failed (interrupted) yapar."""
        ...
