"""Panelin üye uçları. Sözleşmesi contracts/openapi/account.yaml."""

import uuid
from datetime import datetime
from typing import Annotated, Self

from codit_platform.auth import current_admin
from codit_platform.cursors import from_cursor, to_cursor
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from account_service.application.browse_users import BrowseUsers
from account_service.domain.listed_user import ListedUser, UserNotFoundError, UserPosition


class UserSearchRequest(BaseModel):
    limit: Annotated[int, Field(strict=True, ge=1, le=50)] = 20
    cursor: str | None = None


class AdminUserBody(BaseModel):
    user_id: uuid.UUID
    display_name: str
    personal_workspace_id: uuid.UUID
    created_at: datetime
    deleted_at: datetime | None

    @classmethod
    def of(cls, user: ListedUser) -> Self:
        return cls(
            user_id=user.user_id,
            display_name=user.display_name,
            personal_workspace_id=user.personal_workspace_id,
            created_at=user.created_at,
            deleted_at=user.deleted_at,
        )


class AdminUserListBody(BaseModel):
    items: list[AdminUserBody]
    next_cursor: str | None


def admin_users_router(browse: BrowseUsers) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/users", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.post("/search", operation_id="adminSearchUsers")
    async def search_users(body: UserSearchRequest) -> AdminUserListBody:
        after = None if body.cursor is None else from_cursor("user", body.cursor, _position)
        page = await browse.page(after, body.limit)
        return AdminUserListBody(
            items=[AdminUserBody.of(user) for user in page.users],
            next_cursor=None if page.next is None else _cursor(page.next),
        )

    @router.get("/{user_id}", operation_id="adminGetUser")
    async def get_user(user_id: uuid.UUID) -> AdminUserBody:
        try:
            return AdminUserBody.of(await browse.one(user_id))
        except UserNotFoundError as error:
            raise ProblemError(404, "not_found") from error

    return router


def _cursor(position: UserPosition) -> str:
    return to_cursor("user", f"{position.created_at.isoformat()}|{position.user_id}")


def _position(value: str) -> UserPosition:
    created_at, _, user_id = value.partition("|")
    position = UserPosition(datetime.fromisoformat(created_at), uuid.UUID(user_id))
    if position.created_at.tzinfo is None:
        raise ValueError
    return position
