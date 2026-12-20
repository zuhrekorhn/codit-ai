"""Panelin üye listesi. Gerçek hali adapters/user_list.py'de (PostgreSQL)."""

import uuid
from collections.abc import Sequence
from typing import Protocol

from account_service.domain.listed_user import ListedUser, UserPage, UserPosition
from account_service.domain.user_search import UserSearch


class UserList(Protocol):
    async def page(
        self,
        search: UserSearch | None,
        subjects: Sequence[str],
        after: UserPosition | None,
        limit: int,
    ) -> UserPage:
        """Üyeleri en yeniden eskiye döner. Kimliği silinmiş hesaplar listede yoktur.

        search verilirse adı uyanlar ve subjects içindeki açık hesaplar gelir.
        """
        ...

    async def by_id(self, user_id: uuid.UUID) -> ListedUser | None:
        """Üyeyi kimliğiyle bulur, kimliği silinmiş hesabı da döner."""
        ...
