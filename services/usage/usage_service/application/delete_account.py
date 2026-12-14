"""Kullanım senaryosu: hesabını silen kullanıcının kullanım kayıtlarını isimsiz yapar."""

from usage_service.domain.deleted_account import DeletedAccount
from usage_service.ports.deleted_accounts import DeletedAccounts


class DeleteAccount:
    def __init__(self, accounts: DeletedAccounts) -> None:
        self._accounts = accounts

    async def __call__(self, account: DeletedAccount) -> None:
        # Liste, silmeden sonra gelen kayıtları temizlik görevinin bulabilmesi içindir.
        await self._accounts.add(account)
        await self._accounts.anonymize(account)
