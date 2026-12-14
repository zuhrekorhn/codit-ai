"""Onay geçmişinin PostgreSQL'de saklanması (ports/consents.py arayüzünün gerçek hali)."""

import uuid

from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from account_service.adapters.tables import consents
from account_service.domain.consent import ConsentDecision, ConsentRecord


class SqlConsentRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def latest(self, user_id: uuid.UUID) -> tuple[ConsentRecord, ...]:
        # DISTINCT ON: her (tür, karar) ikilisinin yalnızca ilk satırını, yani en yenisini alır.
        newest = (
            select(consents)
            .ext(distinct_on(consents.c.consent_type, consents.c.granted))
            .where(consents.c.user_id == user_id)
            .order_by(consents.c.consent_type, consents.c.granted, consents.c.created_at.desc())
        )
        async with AsyncSession(self._engine) as session:
            rows = await session.execute(newest)
            return tuple(
                ConsentRecord(
                    ConsentDecision(row.consent_type, row.document_version, row.granted),
                    row.created_at,
                )
                for row in rows
            )

    async def add(self, user_id: uuid.UUID, decisions: tuple[ConsentDecision, ...]) -> None:
        rows = [
            {
                "id": uuid.uuid4(),
                "user_id": user_id,
                "consent_type": decision.consent_type,
                "document_version": decision.document_version,
                "granted": decision.granted,
            }
            for decision in decisions
        ]
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(insert(consents), rows)
