"""Silinen hesapların PostgreSQL'deki kaydı (ports/deletions.py arayüzünün gerçek hali)."""

import uuid
from datetime import timedelta

from codit_platform.outbox import write_event
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from account_service.adapters.tables import (
    outbox,
    trial_messages,
    trial_sessions,
    users,
    workspaces,
)
from account_service.domain.deletion import (
    ERASED_DISPLAY_NAME,
    DeletedAccount,
    erased_subject,
)


class SqlAccountDeletions:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def delete(self, user_id: uuid.UUID) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            # Aynı anda gelen iki istekten yalnızca biri satırı değiştirir, olayı da o yazar.
            deleted = await session.execute(
                update(users)
                .where(users.c.id == user_id, users.c.deleted_at.is_(None))
                # Girişi artık silme kapatır, bekleyen engelin işi kalmaz.
                .values(deleted_at=func.now(), is_block_pending=False, updated_at=func.now())
                .returning(users.c.id)
            )
            if deleted.one_or_none() is None:
                return
            # Üye olmadan önceki denemesinde IP'sinin ve cihazının hash'i duruyor.
            trials = select(trial_sessions.c.id).where(trial_sessions.c.user_id == user_id)
            await session.execute(
                delete(trial_messages).where(trial_messages.c.trial_session_id.in_(trials))
            )
            await session.execute(delete(trial_sessions).where(trial_sessions.c.user_id == user_id))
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

    async def waiting_to_erase(
        self, older_than: timedelta, limit: int
    ) -> tuple[DeletedAccount, ...]:
        # Silinme zamanını veritabanı yazar, süre de onun saatiyle ölçülür.
        waiting = (
            select(users.c.id, users.c.keycloak_sub)
            .where(
                users.c.deleted_at < func.now() - older_than,
                users.c.identity_erased_at.is_(None),
            )
            .order_by(users.c.deleted_at)
            .limit(limit)
        )
        async with AsyncSession(self._engine) as session:
            return tuple(DeletedAccount(*row) for row in await session.execute(waiting))

    async def mark_erased(self, user_id: uuid.UUID) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(
                update(users)
                .where(users.c.id == user_id)
                .values(
                    display_name=ERASED_DISPLAY_NAME,
                    keycloak_sub=erased_subject(user_id),
                    # Kaydı silinen kişi giriş de yapamaz, kapatılmayı beklemesine gerek kalmaz.
                    identity_closed_at=func.coalesce(users.c.identity_closed_at, func.now()),
                    identity_erased_at=func.now(),
                    updated_at=func.now(),
                )
            )
