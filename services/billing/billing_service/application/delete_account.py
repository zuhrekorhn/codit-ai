"""Kullanım senaryosu: hesabını silen kullanıcının çalışma alanlarını kapatmak."""

from billing_service.domain.deleted_account import DeletedAccount
from billing_service.ports.deleted_accounts import DeletedAccounts


class DeleteAccount:
    def __init__(self, accounts: DeletedAccounts) -> None:
        self._accounts = accounts

    async def __call__(self, account: DeletedAccount) -> None:
        await self._accounts.close(account)
