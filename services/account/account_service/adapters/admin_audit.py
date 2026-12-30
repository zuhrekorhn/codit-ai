"""Yönetici işlemlerinin kaydı PostgreSQL'de (ports/admin_audit.py arayüzünün gerçek hali)."""

import uuid
from collections.abc import Mapping

from codit_platform.audit import write_audit_log
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from account_service.adapters.tables import audit_logs
from account_service.domain.admin_change import AdminChange, ChangeOutcome
from account_service.domain.block import Actor

CHANGE_FAILED = "user.admin_change_failed"


class SqlAdminAudit:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def started(self, actor: Actor, user_id: uuid.UUID, change: AdminChange) -> None:
        await self._write(actor, user_id, change, None)

    async def failed(
        self, actor: Actor, user_id: uuid.UUID, change: AdminChange, outcome: ChangeOutcome
    ) -> None:
        await self._write(actor, user_id, CHANGE_FAILED, {"change": change, "outcome": outcome})

    async def _write(
        self, actor: Actor, user_id: uuid.UUID, action: str, after: Mapping[str, str] | None
    ) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=actor.user_id,
                actor_roles=actor.roles,
                action=action,
                target_type="user",
                target_id=str(user_id),
                after=after,
            )
