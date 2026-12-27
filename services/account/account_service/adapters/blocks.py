"""Üye engelleri PostgreSQL'de (ports/blocks.py arayüzünün gerçek hali)."""

import uuid
from collections.abc import Awaitable, Callable

from codit_platform.audit import write_audit_log
from sqlalchemy import func, not_, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from account_service.adapters.tables import audit_logs, users
from account_service.domain.block import (
    AccountDeletedError,
    Actor,
    ActorBlockedError,
    BlockReason,
    BlockState,
)
from account_service.domain.listed_user import UserNotFoundError

_IS_WAITING = users.c.is_block_pending & users.c.deleted_at.is_(None)


class SqlUserBlocks:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def change(self, actor: Actor, user_id: uuid.UUID, reason: BlockReason | None) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            # Yöneticinin satırı da kilitlenir. Yoksa iki yönetici birbirini aynı anda engelleyip
            # ikisi de dışarıda kalabilirdi. Sıra sabit olduğu için birbirlerini kilitlemezler.
            locked = await session.execute(
                select(users.c.id, users.c.blocked_at, users.c.deleted_at)
                .where(users.c.id.in_((actor.user_id, user_id)))
                .order_by(users.c.id)
                .with_for_update(key_share=True)
            )
            rows = {row.id: row for row in locked}
            own = rows.get(actor.user_id)
            if own is not None and own.blocked_at is not None:
                raise ActorBlockedError
            row = rows.get(user_id)
            if row is None:
                raise UserNotFoundError
            if row.deleted_at is not None:
                raise AccountDeletedError
            is_blocked = reason is not None
            if (row.blocked_at is not None) == is_blocked:
                return
            await session.execute(
                update(users)
                .where(users.c.id == user_id)
                .values(
                    blocked_at=func.now() if is_blocked else None,
                    is_block_pending=True,
                    updated_at=func.now(),
                )
            )
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=actor.user_id,
                actor_roles=actor.roles,
                action="user.blocked" if is_blocked else "user.unblocked",
                target_type="user",
                target_id=str(user_id),
                after={"reason": reason} if is_blocked else None,
            )

    async def state(self, user_id: uuid.UUID) -> BlockState:
        query = select(users.c.blocked_at, not_(users.c.is_block_pending)).where(
            users.c.id == user_id
        )
        async with self._engine.connect() as connection:
            return BlockState(*(await connection.execute(query)).one())

    async def waiting(self, limit: int) -> tuple[uuid.UUID, ...]:
        query = select(users.c.id).where(_IS_WAITING).order_by(users.c.updated_at).limit(limit)
        async with self._engine.connect() as connection:
            return tuple((await connection.execute(query)).scalars())

    async def apply(self, user_id: uuid.UUID, save: Callable[[str, bool], Awaitable[None]]) -> None:
        async with self._engine.begin() as connection:
            # Kilit, giriş sistemi cevap verene kadar tutulur. Yoksa art arda gelen engelleme ve
            # kaldırma giriş sistemine ters sırayla ulaşabilirdi. Hesap silme de bunu bekler,
            # böylece silinen hesabın girişi yeniden açılmaz.
            row = (
                await connection.execute(
                    select(users.c.keycloak_sub, users.c.blocked_at)
                    .where(users.c.id == user_id, _IS_WAITING)
                    # key_share: o sırada üyenin onayı kaydedilebilir.
                    .with_for_update(key_share=True)
                )
            ).one_or_none()
            if row is None:
                return
            await save(row.keycloak_sub, row.blocked_at is not None)
            await connection.execute(
                update(users).where(users.c.id == user_id).values(is_block_pending=False)
            )
