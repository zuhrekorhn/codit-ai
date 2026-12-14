"""Kullanım senaryosu: hesabını silen kullanıcının sohbetlerini siler."""

from chat_service.domain.deleted_account import DELETED_ACCOUNT_KEPT_FOR, DeletedAccount
from chat_service.ports.deleted_accounts import DeletedAccounts


class DeleteAccount:
    def __init__(self, accounts: DeletedAccounts) -> None:
        self._accounts = accounts

    async def __call__(self, account: DeletedAccount) -> None:
        # Liste, silmeden sonra açılan sohbetleri temizlik görevinin bulabilmesi içindir.
        await self._accounts.add(account)
        await self._accounts.delete_conversations(account, DELETED_ACCOUNT_KEPT_FOR)
