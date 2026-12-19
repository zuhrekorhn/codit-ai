"""Kullanım senaryoları: yöneticinin kredi vermesi ve verilen krediyi geri alması."""

import uuid

from billing_service.domain.credit_entry import CreditEntry
from billing_service.domain.manual_credit import Actor, NewCredit, RequestKey
from billing_service.ports.managed_credits import ManagedCredits


class ManageCredits:
    def __init__(self, credits_: ManagedCredits) -> None:
        self._credits = credits_

    async def grant(self, actor: Actor, request: RequestKey, credit: NewCredit) -> CreditEntry:
        return await self._credits.grant(actor, request, credit)

    async def revoke(self, actor: Actor, grant_id: uuid.UUID, note: str) -> CreditEntry:
        return await self._credits.revoke(actor, grant_id, note)
