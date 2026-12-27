"""Hoş geldin kredisinin ayarı ve üyeye bir kez verilmesi (ports/welcome_credit.py)."""

import uuid
from datetime import datetime
from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import insert, or_, select, true, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from billing_service.adapters.credit_rate import check_rate
from billing_service.adapters.tables import (
    audit_logs,
    credit_grants,
    credit_rate,
    welcome_settings,
    welcome_skips,
)
from billing_service.domain.manual_credit import Actor
from billing_service.domain.welcome_credit import WelcomeCredit


async def is_welcomed(connection: AsyncConnection, workspace_id: uuid.UUID) -> bool:
    """Alana kredi verilmiş ya da kredi kapalıyken geldiği yazılmış mı?"""
    granted = select(credit_grants.c.id).where(
        credit_grants.c.source == "trial", credit_grants.c.source_ref == workspace_id
    )
    skipped = select(welcome_skips.c.workspace_id).where(
        welcome_skips.c.workspace_id == workspace_id
    )
    return bool(await connection.scalar(select(or_(granted.exists(), skipped.exists()))))


async def welcome(connection: AsyncConnection, workspace_id: uuid.UUID, moment: datetime) -> None:
    """Üyenin ilk isteğinde krediyi yazar. Kredi kapalıysa üyenin kapalıyken geldiğini yazar.

    Çağıran önce alanın kilidini almış olmalıdır.
    """
    if await is_welcomed(connection, workspace_id):
        return
    setting = await _read(connection)
    if setting.is_enabled:
        await connection.execute(
            insert(credit_grants).values(
                workspace_id=workspace_id,
                source="trial",
                source_ref=workspace_id,
                amount_millicredits=setting.amount_millicredits,
                granted_at=moment,
            )
        )
    else:
        await connection.execute(
            insert(welcome_skips).values(workspace_id=workspace_id, created_at=moment)
        )


class SqlWelcomeCreditSettings:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def read(self) -> WelcomeCredit:
        async with self._engine.connect() as connection:
            return await _read(connection)

    async def change(self, actor: Actor, setting: WelcomeCredit) -> WelcomeCredit:
        async with AsyncSession(self._engine) as session, session.begin():
            connection = await session.connection()
            await check_rate(connection, setting.credits_per_usd)
            # Aynı anda iki yönetici değiştirirse kayıttaki eski değer yine doğru olur.
            before = await _read(connection, for_update=True)
            await connection.execute(update(welcome_settings).values(_values(setting)))
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=actor.user_id,
                actor_roles=actor.roles,
                action="welcome_credit.updated",
                target_type="welcome_credit",
                target_id="1",
                before=_values(before),
                after=_values(setting),
            )
        return setting


async def _read(connection: AsyncConnection, *, for_update: bool = False) -> WelcomeCredit:
    query = select(welcome_settings, credit_rate.c.credits_per_usd).join(credit_rate, true())
    if for_update:
        query = query.with_for_update(of=welcome_settings)
    row = (await connection.execute(query)).one()
    return WelcomeCredit(row.is_enabled, row.amount_millicredits, row.credits_per_usd)


def _values(setting: WelcomeCredit) -> dict[str, Any]:
    return {
        "is_enabled": setting.is_enabled,
        "amount_millicredits": setting.amount_millicredits,
    }
