"""Panelin üye listesi PostgreSQL'den okunur (ports/user_list.py arayüzünün gerçek hali)."""

import uuid
from typing import Any

from sqlalchemy import Row, Select, select, tuple_
from sqlalchemy.ext.asyncio import AsyncEngine

from account_service.adapters.tables import users, workspaces
from account_service.domain.listed_user import ListedUser, UserPage, UserPosition


class SqlUserList:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def page(self, after: UserPosition | None, limit: int) -> UserPage:
        order = (users.c.created_at, users.c.id)
        # Bir fazlası istenir. Gelirse arkada en az bir sayfa daha vardır.
        query = (
            _listed()
            .where(users.c.identity_erased_at.is_(None))
            .order_by(*(column.desc() for column in order))
            .limit(limit + 1)
        )
        if after is not None:
            query = query.where(tuple_(*order) < (after.created_at, after.user_id))
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        found = tuple(_user(row) for row in rows[:limit])
        has_more = len(rows) > limit
        last = UserPosition(found[-1].created_at, found[-1].user_id) if has_more else None
        return UserPage(found, last)

    async def by_id(self, user_id: uuid.UUID) -> ListedUser | None:
        async with self._engine.connect() as connection:
            row = (await connection.execute(_listed().where(users.c.id == user_id))).one_or_none()
        return None if row is None else _user(row)


def _listed() -> Select[Any]:
    personal = (workspaces.c.created_by == users.c.id) & (workspaces.c.kind == "personal")
    return select(
        users.c.id,
        users.c.display_name,
        workspaces.c.id.label("workspace_id"),
        users.c.created_at,
        users.c.deleted_at,
    ).join(workspaces, personal)


def _user(row: Row[Any]) -> ListedUser:
    return ListedUser(
        user_id=row.id,
        display_name=row.display_name,
        personal_workspace_id=row.workspace_id,
        created_at=row.created_at,
        deleted_at=row.deleted_at,
    )
