"""Silinen hesapların kaydı. Gerçek hali adapters/deleted_accounts.py'de (PostgreSQL)."""

from typing import Protocol

from billing_service.domain.deleted_account import DeletedAccount


class DeletedAccounts(Protocol):
    async def close(self, account: DeletedAccount) -> None:
        """Hesabın çalışma alanlarını kapatır ve kredi notlarını siler. Defter kalır.

        Kapanan alana yeni kredi yazılmaz, yeni rezerv açılmaz. Açık rezerv, cevabı bitince kapanır.
        """
        ...
