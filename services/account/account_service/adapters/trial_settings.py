"""Misafir ayarının PostgreSQL'deki hali (ports/trial_settings.py arayüzünün gerçek hali)."""

from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from account_service.adapters.tables import audit_logs, trial_settings
from account_service.domain.block import Actor
from account_service.domain.trial import TrialLimits, TrialSettings


class SqlTrialSettings:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def read(self) -> TrialSettings:
        async with self._engine.connect() as connection:
            return await _read(connection)

    async def change(self, actor: Actor, settings: TrialSettings) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            # Aynı anda iki yönetici değiştirirse kayıttaki eski değer yine doğru olur.
            before = await _read(await session.connection(), for_update=True)
            if before == settings:
                return
            await session.execute(update(trial_settings).values(_columns(settings)))
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=actor.user_id,
                actor_roles=actor.roles,
                action="trial_settings.updated",
                target_type="trial_settings",
                target_id="1",
                before=_columns(before),
                after=_columns(settings),
            )


async def _read(connection: AsyncConnection, *, for_update: bool = False) -> TrialSettings:
    """Satırı migration yazar. Satır yoksa hata çıkar, misafir varsayılan bir değerle yazamaz."""
    query = select(trial_settings)
    if for_update:
        query = query.with_for_update()
    row = (await connection.execute(query)).one()
    limits = TrialLimits(row.messages_per_device, row.messages_per_ip, row.daily_cap)
    return TrialSettings(row.is_open, limits)


def _columns(settings: TrialSettings) -> dict[str, Any]:
    return {
        "is_open": settings.is_open,
        "messages_per_device": settings.limits.per_device,
        "messages_per_ip": settings.limits.per_ip,
        "daily_cap": settings.limits.total,
    }
