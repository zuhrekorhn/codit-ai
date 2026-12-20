"""Yönetici üyelere bakar ve arar. Ad ve tarih veritabanından, e-posta Keycloak'tan gelir."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from account_service.domain.listed_user import (
    ListedUser,
    UserNotFoundError,
    UserPage,
    UserPosition,
)
from account_service.domain.user_search import UserSearch
from account_service.domain.workspace_owner import OwnedWorkspace
from account_service.ports.user_directory import (
    DirectoryMatches,
    DirectoryUnavailableError,
    UserDirectory,
)
from account_service.ports.user_list import UserList


@dataclass(frozen=True)
class FoundUsers:
    page: UserPage
    emails: Mapping[uuid.UUID, str | None]
    # False ise Keycloak'a ulaşılamadı. Arama yalnızca ada göre yapılmıştır.
    emails_available: bool = True
    is_partial: bool = False


class BrowseUsers:
    def __init__(self, users: UserList, directory: UserDirectory) -> None:
        self._users = users
        self._directory = directory

    async def page(
        self, search: UserSearch | None, after: UserPosition | None, limit: int
    ) -> FoundUsers:
        matches = DirectoryMatches({})
        available = True
        if search is not None and search.id is None:
            try:
                matches = await self._directory.find(search.words)
            except DirectoryUnavailableError:
                available = False
        page = await self._users.page(search, tuple(matches.emails), after, limit)
        if not available:
            return FoundUsers(page, {}, emails_available=False)
        emails, available = await self._emails(page.users, matches.emails)
        return FoundUsers(page, emails, available, matches.is_partial)

    async def one(self, user_id: uuid.UUID) -> FoundUsers:
        user = await self._users.by_id(user_id)
        if user is None:
            raise UserNotFoundError
        emails, available = await self._emails((user,), {})
        return FoundUsers(UserPage((user,), None), emails, available)

    async def workspaces(self, ids: Sequence[uuid.UUID]) -> tuple[OwnedWorkspace, ...]:
        return await self._users.workspaces(ids)

    async def _emails(
        self, users: Sequence[ListedUser], known: Mapping[str, str | None]
    ) -> tuple[dict[uuid.UUID, str | None], bool]:
        """Silinen hesabın e-postası gösterilmez. Aramadan gelenler yeniden sorulmaz."""
        active = [user for user in users if user.deleted_at is None]
        missing = [user.subject for user in active if user.subject not in known]
        available = True
        try:
            known = {**known, **await self._directory.emails(missing)}
        except DirectoryUnavailableError:
            available = False
        return {user.user_id: known.get(user.subject) for user in active}, available
