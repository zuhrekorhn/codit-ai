"""Üyelik kuralının PostgreSQL'deki hali (ports/signup_settings.py arayüzünün gerçek hali)."""

from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from account_service.adapters.tables import audit_logs, signup_settings
from account_service.domain.block import Actor
from account_service.domain.signup import OpenTo, SignupRule


class SqlSignupSettings:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def read(self) -> SignupRule:
        async with self._engine.connect() as connection:
            return await _read(connection)

    async def change(self, actor: Actor, rule: SignupRule) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            # Aynı anda iki yönetici değiştirirse kayıttaki eski değer yine doğru olur.
            before = await _read(await session.connection(), for_update=True)
            if before == rule:
                return
            await session.execute(update(signup_settings).values(_columns(rule)))
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=actor.user_id,
                actor_roles=actor.roles,
                action="signup_settings.updated",
                target_type="signup_settings",
                target_id="1",
                before=_columns(before),
                after=_columns(rule),
            )


async def _read(connection: AsyncConnection, *, for_update: bool = False) -> SignupRule:
    """Satırı migration yazar. Satır yoksa hata çıkar, üyelik herkese açık sayılmaz."""
    query = select(signup_settings)
    if for_update:
        query = query.with_for_update()
    row = (await connection.execute(query)).one()
    return SignupRule(OpenTo(row.open_to), tuple(row.domains))


def _columns(rule: SignupRule) -> dict[str, Any]:
    return {"open_to": rule.open_to.value, "domains": list(rule.domains)}
