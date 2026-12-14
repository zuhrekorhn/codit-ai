"""Silinen hesapların kaydı. Gerçek hali adapters/deletions.py'de (PostgreSQL)."""

import uuid
from datetime import timedelta
from typing import Protocol

from account_service.domain.deletion import DeletedAccount


class AccountDeletions(Protocol):
    async def delete(self, user_id: uuid.UUID) -> None:
        """Hesabı silinmiş sayar ve user.deleted olayını yazar: ya ikisi ya hiçbiri.

        Hesap zaten silinmişse hiçbir şey yazmaz.
        """
        ...

    async def waiting_to_close(self, limit: int) -> tuple[DeletedAccount, ...]:
        """Silinmiş ama girişi henüz kapatılmamış hesaplar, en eskisi önce."""
        ...

    async def mark_closed(self, user_id: uuid.UUID) -> None:
        """Hesabın girişinin kapatıldığını yazar."""
        ...

    async def waiting_to_erase(
        self, older_than: timedelta, limit: int
    ) -> tuple[DeletedAccount, ...]:
        """older_than'dan önce silinmiş, ama kimliği hâlâ duran hesaplar, en eskisi önce."""
        ...

    async def mark_erased(self, user_id: uuid.UUID) -> None:
        """Adın ve Keycloak kimliğinin yerine kişiyi göstermeyen değerler yazar."""
        ...
