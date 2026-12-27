"""Yöneticinin değiştirdiği krediler. Gerçek hali adapters/managed_credits.py'de (PostgreSQL)."""

import uuid
from typing import Protocol

from billing_service.domain.credit_entry import CreditEntry
from billing_service.domain.manual_credit import Actor, NewCredit, RequestKey


class ManagedCredits(Protocol):
    async def grant(self, actor: Actor, request: RequestKey, credit: NewCredit) -> CreditEntry:
        """Krediyi ve denetim kaydını birlikte yazar.

        Aynı istek tekrar gelirse yeni kredi vermez, ilk cevabı döner. Oran o sırada değiştiyse
        CreditRateChangedError fırlatır.
        """
        ...

    async def revoke(self, actor: Actor, grant_id: uuid.UUID, note: str) -> CreditEntry:
        """Kredinin harcanmamış ve ayrılmamış kısmını düşen bir satır yazar."""
        ...
