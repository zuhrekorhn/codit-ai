"""Kredi defterinin bir satırı ve listede kalınan yer."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from billing_service.domain.credits import CreditSource

EntryType = Literal["grant", "spend", "expire", "revoke"]
SpentOn = Literal["chat", "media"]


@dataclass(frozen=True)
class ListPosition:
    """Sayfanın son satırı. Aynı anda yazılan satırları kimlik ayırır."""

    created_at: datetime
    id: uuid.UUID


@dataclass(frozen=True)
class CreditEntry:
    id: uuid.UUID
    type: EntryType
    amount_millicredits: int
    grant_id: uuid.UUID
    source: CreditSource
    remaining_millicredits: int | None
    spent_on: SpentOn | None
    note: str | None
    expires_at: datetime | None
    created_at: datetime

    @property
    def position(self) -> ListPosition:
        return ListPosition(self.created_at, self.id)


@dataclass(frozen=True)
class EntryFilter:
    """since dahil, until hariç. Boş bırakılan alan süzmez."""

    types: frozenset[EntryType] = frozenset()
    since: datetime | None = None
    until: datetime | None = None


@dataclass(frozen=True)
class EntryPage:
    items: Sequence[CreditEntry]
    next_after: ListPosition | None
