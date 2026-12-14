"""Silinmiş hesapların saklandığı yer. Gerçek hali adapters/deleted_accounts.py'de (PostgreSQL)."""

from datetime import timedelta
from typing import Protocol

from chat_service.domain.deleted_account import DeletedAccount


class DeletedAccounts(Protocol):
    """İki yazma aynı transaction'dadır. Onu bu arayüzü veren taraf açar ve kapatır."""

    async def add(self, account: DeletedAccount) -> None:
        """Hesabı silinmişler listesine yazar. Zaten listedeyse ilk kayıt kalır."""
        ...

    async def delete_conversations(self, account: DeletedAccount, keep_for: timedelta) -> None:
        """Hesabın sohbetlerini gizler, keep_for sonra silinmelerini ve akan cevapların
        durdurulmasını ister. Daha önce silinecek sohbetin zamanını uzatmaz."""
        ...
