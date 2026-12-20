"""Yönetici üyelere bakar."""

import uuid

from account_service.domain.listed_user import (
    ListedUser,
    UserNotFoundError,
    UserPage,
    UserPosition,
)
from account_service.ports.user_list import UserList


class BrowseUsers:
    def __init__(self, users: UserList) -> None:
        self._users = users

    async def page(self, after: UserPosition | None, limit: int) -> UserPage:
        return await self._users.page(after, limit)

    async def one(self, user_id: uuid.UUID) -> ListedUser:
        user = await self._users.by_id(user_id)
        if user is None:
            raise UserNotFoundError
        return user
