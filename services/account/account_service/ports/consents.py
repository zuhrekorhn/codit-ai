"""Onay geçmişinin saklandığı yer. Gerçek hali adapters/consents.py'de (PostgreSQL)."""

import uuid
from typing import Protocol

from account_service.domain.consent import ConsentDecision, ConsentRecord


class ConsentRepository(Protocol):
    async def latest(self, user_id: uuid.UUID) -> tuple[ConsentRecord, ...]:
        """Her tür için en son verilen onayı ve en son "hayır" kararını döner.

        Geri alınan bir onayın hangi sürüme ait olduğu ancak ikisine birden bakınca bulunur.
        """
        ...

    async def add(self, user_id: uuid.UUID, decisions: tuple[ConsentDecision, ...]) -> None:
        """Her karar için yeni bir satır yazar: ya hepsi ya hiçbiri. Eski satırlar değişmez."""
        ...
