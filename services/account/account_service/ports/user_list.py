"""Panelin üye listesi. Gerçek hali adapters/user_list.py'de (PostgreSQL)."""

import uuid
from typing import Protocol

from account_service.domain.listed_user import ListedUser, UserPage, UserPosition


class UserList(Protocol):
    async def page(self, after: UserPosition | None, limit: int) -> UserPage:
        """Üyeleri en yeniden eskiye döner. Kimliği silinmiş hesaplar listede yoktur."""
        ...

    async def by_id(self, user_id: uuid.UUID) -> ListedUser | None:
        """Üyeyi kimliğiyle bulur, kimliği silinmiş hesabı da döner."""
        ...
