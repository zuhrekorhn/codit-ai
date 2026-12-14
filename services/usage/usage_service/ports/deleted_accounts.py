"""Silinmiş hesapların saklandığı yer. Gerçek hali adapters/deleted_accounts.py'de (PostgreSQL)."""

from typing import Protocol

from usage_service.domain.deleted_account import DeletedAccount


class DeletedAccounts(Protocol):
    """İki yazma aynı transaction'dadır. Onu bu arayüzü veren taraf açar ve kapatır."""

    async def add(self, account: DeletedAccount) -> None:
        """Hesabı silinmişler listesine yazar. Zaten listedeyse ilk kayıt kalır."""
        ...

    async def anonymize(self, account: DeletedAccount) -> None:
        """Hesabın kullanım kayıtlarını isimsiz yapar. Tekrar çalışınca bir şey değişmez."""
        ...
