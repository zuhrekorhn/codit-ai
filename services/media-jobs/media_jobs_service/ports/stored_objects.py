"""Depodaki nesnelerin listesi (ADR 0016, "Sahipsiz nesne").

FileStore'dan ayrı, çünkü yalnızca kaydı olmayan nesneleri arayan döngüler listeye bakar.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol


@dataclass(frozen=True)
class StoredObject:
    key: str
    modified_at: datetime


class ObjectListing(Protocol):
    async def list_page(
        self, prefix: str, *, after: str | None, limit: int, wait: float
    ) -> list[StoredObject]:
        """Önekteki nesneler anahtar sırasıyla, after'dan sonrakiler, en fazla limit tane.

        limit'ten kısa sayfa son sayfadır. wait FileStore'daki gibidir.
        """
        ...


class ClosedPrefixes(Protocol):
    async def closed_workspaces(self, *, within: timedelta) -> list[uuid.UUID]:
        """Son within süresinde silinen hesapların çalışma alanları."""
        ...

    async def recorded_keys(self, keys: list[str]) -> set[str]:
        """Verilen anahtarlardan dosya satırı olanlar."""
        ...


class OrphanRows(Protocol):
    async def has_files(self) -> bool:
        """Dosya tablosunda en az bir satır var mı."""
        ...

    async def recorded_keys(self, keys: list[str]) -> set[str]:
        """Verilen anahtarlardan dosya satırı olanlar."""
        ...
