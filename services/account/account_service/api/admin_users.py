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
from account_service.domain.user_search import SearchTooShortError, UserSearch, parse_search


class UserSearchRequest(BaseModel):
    query: Annotated[str, Field(max_length=200)] | None = None
    limit: Annotated[int, Field(strict=True, ge=1, le=50)] = 20
    cursor: str | None = None


class AdminUserBody(BaseModel):
    user_id: uuid.UUID
    display_name: str
    email: str | None
    personal_workspace_id: uuid.UUID
    created_at: datetime
    deleted_at: datetime | None

    @classmethod
    def of(cls, user: ListedUser, email: str | None) -> Self:
        return cls(
            user_id=user.user_id,
            display_name=user.display_name,
            email=email,
            personal_workspace_id=user.personal_workspace_id,
            created_at=user.created_at,
            deleted_at=user.deleted_at,
        )


class AdminUserDetailBody(AdminUserBody):
    email_available: bool


class AdminUserListBody(BaseModel):
    items: list[AdminUserBody]
    next_cursor: str | None
    emails_available: bool
    is_partial: bool


def admin_users_router(browse: BrowseUsers) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/users", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.post("/search", operation_id="adminSearchUsers")
    async def search_users(body: UserSearchRequest) -> AdminUserListBody:
        after = None if body.cursor is None else from_cursor("user", body.cursor, _position)
        found = await browse.page(_search(body.query), after, body.limit)
        page = found.page
        return AdminUserListBody(
            items=[AdminUserBody.of(user, found.emails.get(user.user_id)) for user in page.users],
            next_cursor=None if page.next is None else _cursor(page.next),
            emails_available=found.emails_available,
            is_partial=found.is_partial,
        )

    @router.get("/{user_id}", operation_id="adminGetUser")
    async def get_user(user_id: uuid.UUID) -> AdminUserDetailBody:
        try:
            found = await browse.one(user_id)
        except UserNotFoundError as error:
            raise ProblemError(404, "not_found") from error
        body = AdminUserBody.of(found.page.users[0], found.emails.get(user_id))
        return AdminUserDetailBody(**body.model_dump(), email_available=found.emails_available)

    return router


def _search(query: str | None) -> UserSearch | None:
    if query is None:
        return None
    try:
        return parse_search(query)
    except SearchTooShortError as error:
        errors = [{"field": "query", "code": "too_short"}]
        raise ProblemError(422, "validation_failed", extra={"errors": errors}) from error


def _cursor(position: UserPosition) -> str:
    return to_cursor("user", f"{position.created_at.isoformat()}|{position.user_id}")


def _position(value: str) -> UserPosition:
    created_at, _, user_id = value.partition("|")
    position = UserPosition(datetime.fromisoformat(created_at), uuid.UUID(user_id))
    if position.created_at.tzinfo is None:
        raise ValueError
    return position
