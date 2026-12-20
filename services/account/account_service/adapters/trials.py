"""Deneme oturumlarının PostgreSQL'deki kaydı (ports/trials.py'deki TrialSessions)."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime

from sqlalchemy import func, insert, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from account_service.adapters.tables import trial_messages, trial_sessions
from account_service.domain.trial import TrialMessage, TrialSession, TrialUsage, Visitor

# Ücretsiz mesajları sayan transaction'ların ortak kilidi. Değerin bir anlamı yok, yalnızca
# account veritabanındaki başka bir advisory kilitle aynı olmamalı.
LEDGER_LOCK = 290_001


async def claim_trial(session: AsyncSession, session_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    """Profil açan transaction da bunu kullanır, oturum profille birlikte bağlanır."""
    table = trial_sessions.c
    claimed = await session.execute(
        update(trial_sessions)
        .where(table.id == session_id, or_(table.user_id.is_(None), table.user_id == user_id))
        .values(user_id=user_id, claimed_at=func.coalesce(table.claimed_at, func.now()))
        .returning(table.id)
    )
    return claimed.one_or_none() is not None


class SqlTrialSessions:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def add(self, session_id: uuid.UUID, visitor: Visitor, now: datetime) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(
                insert(trial_sessions).values(
                    id=session_id,
                    ip_hash=visitor.ip_hash,
                    device_hash=visitor.device_hash,
                    created_at=now,
                )
            )

    async def find(self, session_id: uuid.UUID) -> TrialSession | None:
        async with AsyncSession(self._engine) as session:
            return await _SqlLedger(session).session(session_id)

    async def claim(self, session_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        async with AsyncSession(self._engine) as session, session.begin():
            return await claim_trial(session, session_id, user_id)

    async def usage(self, visitor: Visitor, since: datetime) -> TrialUsage:
        async with AsyncSession(self._engine) as session:
            return await _SqlLedger(session).usage(visitor, since)

    @asynccontextmanager
    async def ledger(self) -> AsyncIterator["_SqlLedger"]:
        async with AsyncSession(self._engine) as session, session.begin():
            # Günlük tavan bütün oturumların toplamıdır, bu yüzden tek bir oturumu kilitlemek
            # yetmez. Kilit transaction bitince kendiliğinden açılır.
            await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": LEDGER_LOCK})
            yield _SqlLedger(session)


class _SqlLedger:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def session(self, session_id: uuid.UUID) -> TrialSession | None:
        table = trial_sessions.c
        query = select(
            table.id, table.ip_hash, table.device_hash, table.user_id, table.claimed_at
        ).where(table.id == session_id)
        row = (await self._session.execute(query)).one_or_none()
        if row is None:
            return None
        visitor = Visitor(row.ip_hash, row.device_hash)
        return TrialSession(row.id, visitor, row.user_id, row.claimed_at)

    async def message(self, message_id: uuid.UUID) -> TrialMessage | None:
        table = trial_messages.c
        query = select(table.message_id, table.trial_session_id, table.retry_of)
        row = (
            await self._session.execute(query.where(table.message_id == message_id))
        ).one_or_none()
        return None if row is None else TrialMessage(*row)

    async def retries(self, message_id: uuid.UUID) -> int:
        query = select(func.count()).where(trial_messages.c.retry_of == message_id)
        return (await self._session.execute(query)).scalar_one()

    async def add(self, message: TrialMessage, now: datetime) -> None:
        await self._session.execute(
            insert(trial_messages).values(
                message_id=message.message_id,
                trial_session_id=message.session_id,
                retry_of=message.retry_of,
                created_at=now,
            )
        )

    async def usage(self, visitor: Visitor, since: datetime) -> TrialUsage:
        count = func.count()
        is_new = trial_messages.c.retry_of.is_(None)
        query = (
            select(
                count.filter(trial_sessions.c.device_hash == visitor.device_hash, is_new),
                count.filter(trial_sessions.c.ip_hash == visitor.ip_hash),
                count,
            )
            .select_from(trial_messages.join(trial_sessions))
            .where(trial_messages.c.created_at >= since)
        )
        device, ip, total = (await self._session.execute(query)).one()
        return TrialUsage(device, ip, total)
