"""Panelin üye listesi PostgreSQL'den okunur (ports/user_list.py arayüzünün gerçek hali)."""

import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import ColumnElement, Row, Select, and_, func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncEngine

from account_service.adapters.tables import users, workspaces
from account_service.domain.listed_user import ListedUser, UserPage, UserPosition
from account_service.domain.user_search import UserSearch
from account_service.domain.workspace_owner import OwnedWorkspace


class SqlUserList:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def page(
        self,
        search: UserSearch | None,
        subjects: Sequence[str],
        after: UserPosition | None,
        limit: int,
    ) -> UserPage:
        order = (users.c.created_at, users.c.id)
        # Bir fazlası istenir. Gelirse arkada en az bir sayfa daha vardır.
        query = (
            _listed()
            .where(users.c.identity_erased_at.is_(None))
            .order_by(*(column.desc() for column in order))
            .limit(limit + 1)
        )
        if search is not None:
            query = query.where(_matches(search, subjects))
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

    async def by_subjects(self, subjects: Sequence[str]) -> Mapping[str, ListedUser]:
        query = _listed().where(users.c.keycloak_sub.in_(subjects))
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        return {row.keycloak_sub: _user(row) for row in rows}

    async def workspaces(self, ids: Sequence[uuid.UUID]) -> tuple[OwnedWorkspace, ...]:
        query = (
            select(workspaces.c.id, workspaces.c.kind, workspaces.c.name)
            .add_columns(users.c.id, users.c.display_name, users.c.deleted_at.is_not(None))
            .join(users, users.c.id == workspaces.c.created_by)
            .where(workspaces.c.id.in_(ids))
            .order_by(workspaces.c.id)
        )
        async with self._engine.connect() as connection:
            return tuple(OwnedWorkspace(*row) for row in await connection.execute(query))


def _matches(search: UserSearch, subjects: Sequence[str]) -> ColumnElement[bool]:
    if search.id is not None:
        return or_(users.c.id == search.id, workspaces.c.id == search.id)
    # Aranan kelimeler de aynı kuralla küçültülmüştür (domain/user_search.py).
    name = func.lower(func.translate(users.c.display_name, "İIı", "iii"))
    in_name = and_(*(name.contains(word, autoescape=True) for word in search.words))
    # Hesabını silen kişi e-postasıyla aranamaz.
    in_directory = users.c.keycloak_sub.in_(subjects) & users.c.deleted_at.is_(None)
    return or_(in_name, in_directory)


def _listed() -> Select[Any]:
    personal = (workspaces.c.created_by == users.c.id) & (workspaces.c.kind == "personal")
    return select(
        users.c.id,
        users.c.keycloak_sub,
        users.c.display_name,
        workspaces.c.id.label("workspace_id"),
        users.c.created_at,
        users.c.deleted_at,
        users.c.blocked_at,
        users.c.is_block_pending,
    ).join(workspaces, personal)


def _user(row: Row[Any]) -> ListedUser:
    return ListedUser(
        user_id=row.id,
        subject=row.keycloak_sub,
        display_name=row.display_name,
        personal_workspace_id=row.workspace_id,
        created_at=row.created_at,
        deleted_at=row.deleted_at,
        blocked_at=row.blocked_at,
        is_block_pending=row.is_block_pending,
    )
