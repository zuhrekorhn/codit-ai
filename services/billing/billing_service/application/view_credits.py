"""Kullanım senaryoları: kalan krediyi ve kredi hareketlerini görmek."""

import uuid

from billing_service.domain.credit_entry import EntryFilter, EntryPage, ListPosition
from billing_service.domain.credits import Credits
from billing_service.ports.credit_ledger import CreditLedger


class ViewCredits:
    def __init__(self, ledger: CreditLedger) -> None:
        self._ledger = ledger

    async def as_member(self, workspace_id: uuid.UUID) -> Credits:
        """Üyenin ilk isteğinde hoş geldin kredisi de yazılır.

        Üyelik olayı beklenmez. Olay geç gelseydi yeni üye ilk mesajında kredi hatası alırdı.
        """
        await self._ledger.ensure_welcome(workspace_id)
        return await self._ledger.credits(workspace_id)

    async def as_admin(self, workspace_id: uuid.UUID) -> Credits:
        return await self._ledger.credits(workspace_id)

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
