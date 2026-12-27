"""Kredi defteri. Gerçek hali adapters/credit_ledger.py'de (PostgreSQL)."""

import uuid
from collections.abc import Sequence
from typing import Protocol

from billing_service.domain.credit_entry import CreditEntry, EntryFilter, ListPosition
from billing_service.domain.credits import Credits


class CreditLedger(Protocol):
    async def credits(self, workspace_id: uuid.UUID) -> Credits:
        """Süresi dolmamış krediler ve açık rezervler. Hiçbir şey yazmaz."""
        ...

    async def ensure_welcome(self, workspace_id: uuid.UUID) -> None:
        """Üyenin ilk isteğinde hoş geldin kredisini yazar. Kredi kapalıysa hiç verilmez.

        Aynı anda iki istek gelse de bir kez yazılır.

        Hesap silinmişse hiçbir şey yazmadan WorkspaceClosedError fırlatır.
        """
        ...

    async def entries(
        self,
        workspace_id: uuid.UUID,
        wanted: EntryFilter,
        *,
        after: ListPosition | None,
        limit: int,
    ) -> Sequence[CreditEntry]:
        """Süzgece uyan giren ve düşen krediler, en yenisi önce."""
        ...
