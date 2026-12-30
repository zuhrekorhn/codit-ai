"""Panelin üye listesi. Gerçek hali adapters/user_list.py'de (PostgreSQL)."""

import uuid
from collections.abc import Mapping, Sequence
from typing import Protocol

from account_service.domain.listed_user import ListedUser, UserPage, UserPosition
from account_service.domain.user_search import UserSearch
from account_service.domain.workspace_owner import OwnedWorkspace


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

    async def by_subjects(self, subjects: Sequence[str]) -> Mapping[str, ListedUser]:
        """Üyeleri Keycloak kimliğiyle bulur. Profili olmayan kişi cevapta yoktur."""
        ...

    async def workspaces(self, ids: Sequence[uuid.UUID]) -> tuple[OwnedWorkspace, ...]:
        """Alanları sahipleriyle döner. Bulunmayan alan cevapta yoktur."""
        ...
