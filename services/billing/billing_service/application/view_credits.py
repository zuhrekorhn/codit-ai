"""Kullanım senaryoları: kalan krediyi ve kredi hareketlerini görmek."""

import uuid
from dataclasses import dataclass

from billing_service.domain.credit_entry import EntryFilter, EntryPage, ListPosition
from billing_service.domain.credit_rate import CreditsPerUsd
from billing_service.domain.credits import Credits
from billing_service.ports.credit_ledger import CreditLedger
from billing_service.ports.credit_rate import CreditRateSettings


@dataclass(frozen=True)
class Balance:
    credits: Credits
    # Ekrandaki sayı bununla hesaplanır. Bakiyeyle birlikte gider, sayfa ikisini ayrı okumaz.
    credits_per_usd: CreditsPerUsd


class ViewCredits:
    def __init__(self, ledger: CreditLedger, rate: CreditRateSettings) -> None:
        self._ledger = ledger
        self._rate = rate

    async def as_member(self, workspace_id: uuid.UUID) -> Balance:
        """Üyenin ilk isteğinde hoş geldin kredisi de yazılır.

        Üyelik olayı beklenmez. Olay geç gelseydi yeni üye ilk mesajında kredi hatası alırdı.
        """
        await self._ledger.ensure_welcome(workspace_id)
        return await self.as_admin(workspace_id)

    async def as_admin(self, workspace_id: uuid.UUID) -> Balance:
        return Balance(await self._ledger.credits(workspace_id), await self._rate.read())

    async def entries(
        self,
        workspace_id: uuid.UUID,
        wanted: EntryFilter,
        *,
        after: ListPosition | None,
        limit: int,
    ) -> EntryPage:
        # Bir satır fazla istenir, böylece başka sayfa olup olmadığı anlaşılır.
        found = await self._ledger.entries(workspace_id, wanted, after=after, limit=limit + 1)
        shown = found[:limit]
        return EntryPage(shown, shown[-1].position if len(found) > limit else None)
