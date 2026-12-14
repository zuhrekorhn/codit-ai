"""Silinen hesapların PostgreSQL'deki kaydı (ports/deletions.py arayüzünün gerçek hali)."""

import uuid

from codit_platform.outbox import write_event
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from account_service.adapters.tables import outbox, users, workspaces
from account_service.domain.deletion import DeletedAccount


class SqlAccountDeletions:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def delete(self, user_id: uuid.UUID) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            # Aynı anda gelen iki istekten yalnızca biri satırı değiştirir, olayı da o yazar.
            deleted = await session.execute(
                update(users)
                .where(users.c.id == user_id, users.c.deleted_at.is_(None))
                .values(deleted_at=func.now(), updated_at=func.now())
                .returning(users.c.id)
            )
            if deleted.one_or_none() is None:
                return
            # Kullanıcıyla birlikte kişisel alanı kapanır. Ekip alanı diğer üyelerindir.
            closed = await session.execute(
                select(workspaces.c.id).where(
                    workspaces.c.created_by == user_id, workspaces.c.kind == "personal"
                )
            )
            await write_event(
                session,
                outbox,
                event_type="user.deleted",
                event_version=1,
                payload={
                    "user_id": str(user_id),
                    "workspace_ids": [str(workspace_id) for workspace_id in closed.scalars()],
                },
            )

    async def waiting_to_close(self, limit: int) -> tuple[DeletedAccount, ...]:
        waiting = (
            select(users.c.id, users.c.keycloak_sub)
            .where(users.c.deleted_at.is_not(None), users.c.identity_closed_at.is_(None))
            .order_by(users.c.deleted_at)
            .limit(limit)
        )
        async with AsyncSession(self._engine) as session:
            return tuple(DeletedAccount(*row) for row in await session.execute(waiting))

    async def mark_closed(self, user_id: uuid.UUID) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(
                update(users).where(users.c.id == user_id).values(identity_closed_at=func.now())
            )
