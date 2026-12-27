"""Şikâyetlerin saklanması. Gerçek hali adapters/message_reports.py dosyasında."""

import uuid
from typing import Protocol

from chat_service.domain.report import (
    Report,
    ReportCount,
    ReportPosition,
    Reviewer,
    StoredReport,
)


class MessageReports(Protocol):
    async def add(self, message_id: uuid.UUID, report: Report) -> None:
        """Şikâyeti yazar. Bu cevap daha önce şikâyet edildiyse ilk kayıt kalır.

        Mesajın kimin olduğuna bakmaz, onu çağıran denetler.
        """
        ...


class ReportedMessages(Protocol):
    async def latest(
        self, *, is_reviewed: bool | None, after: ReportPosition | None, limit: int
    ) -> list[StoredReport]:
        """En yeniden eskiye. Açılamayan not listeyi bozmaz, o satır notsuz gelir."""
        ...

    async def counts(self) -> list[ReportCount]: ...

    async def review(self, reviewer: Reviewer, message_id: uuid.UUID) -> None:
        """Bakıldı diye işaretler ve aynı transaction'da denetim kaydını yazar.

        Zaten bakıldıysa bir şey yazmaz. Şikâyet yoksa ReportNotFoundError verir.
        """
        ...
