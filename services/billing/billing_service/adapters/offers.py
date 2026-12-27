"""Satılacak şeylerin PostgreSQL'deki menüsü (ports/offers.py)."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import Row, Table, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from billing_service.adapters.credit_rate import check_rate
from billing_service.adapters.tables import audit_logs, credit_packs, credit_rate, plans
from billing_service.domain.credit_rate import CreditsPerUsd
from billing_service.domain.manual_credit import Actor
from billing_service.domain.offer import (
    Menu,
    Offer,
    OfferChangedError,
    OfferContent,
    OfferNameTakenError,
    OfferNotFoundError,
)

# Denetim kaydında kaydın türü. İşlemin adı da bununla başlar.
_KINDS = {plans.name: "plan", credit_packs.name: "credit_pack"}


class SqlOffers:
    """table: plans ya da credit_packs. İkisi aynı kurallarla yönetilir."""

    def __init__(self, engine: AsyncEngine, table: Table) -> None:
        self._engine = engine
        self._table = table

    async def read(self) -> Menu:
        async with self._engine.connect() as connection:
            rate = (await connection.execute(select(credit_rate.c.credits_per_usd))).scalar_one()
            table = self._table
            query = select(table).order_by(table.c.price_usd_cents, table.c.name)
            return Menu([_offer(row) for row in await connection.execute(query)], rate)

    async def add(self, actor: Actor, content: OfferContent, seen_rate: CreditsPerUsd) -> Offer:
        async with self._saving(seen_rate) as session:
            statement = insert(self._table).values(self._row(content)).returning(self._table)
            offer = _offer((await session.execute(statement)).one())
            await self._audit(session, actor, "created", offer)
            return offer

    async def change(
        self,
        actor: Actor,
        offer_id: uuid.UUID,
        content: OfferContent,
        *,
        seen_at: datetime,
        seen_rate: CreditsPerUsd,
    ) -> Offer:
        table = self._table
        async with self._saving(seen_rate) as session:
            query = select(table).where(table.c.id == offer_id).with_for_update()
            row = (await session.execute(query)).one_or_none()
            if row is None:
                raise OfferNotFoundError
            before = _offer(row)
            # Cevabı yolda kaybolan istek tekrar gelirse hata almaz.
            if before.content == content:
                return before
            if before.updated_at != seen_at:
                raise OfferChangedError
            statement = (
                update(table)
                .where(table.c.id == offer_id)
                .values(self._row(content) | {"updated_at": func.now()})
                .returning(table)
            )
            offer = _offer((await session.execute(statement)).one())
            await self._audit(session, actor, "updated", offer, before)
            return offer

    @asynccontextmanager
    async def _saving(self, seen_rate: CreditsPerUsd) -> AsyncIterator[AsyncSession]:
        try:
            async with AsyncSession(self._engine) as session, session.begin():
                await check_rate(await session.connection(), seen_rate)
                yield session
        except IntegrityError as error:
            constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
            if constraint != f"uq_{self._table.name}_name":
                raise
            raise OfferNameTakenError from None

    async def _audit(
        self,
        session: AsyncSession,
        actor: Actor,
        verb: str,
        offer: Offer,
        before: Offer | None = None,
    ) -> None:
        kind = _KINDS[self._table.name]
        await write_audit_log(
            session,
            audit_logs,
            actor_user_id=actor.user_id,
            actor_roles=actor.roles,
            action=f"{kind}.{verb}",
            target_type=kind,
            target_id=str(offer.id),
            before=None if before is None else self._row(before.content),
            after=self._row(offer.content),
        )

    def _row(self, content: OfferContent) -> dict[str, Any]:
        row = {
            "name": content.name,
            "price_usd_cents": content.price_usd_cents,
            "millicredits": content.millicredits,
            "features": list(content.features),
            "is_active": content.is_active,
        }
        # Ek paketin özelliği yoktur, onun tablosunda bu sütun da yok.
        return {name: value for name, value in row.items() if name in self._table.c}


def _offer(row: Row[Any]) -> Offer:
    content = OfferContent(
        name=row.name,
        price_usd_cents=row.price_usd_cents,
        millicredits=row.millicredits,
        features=tuple(getattr(row, "features", ())),
        is_active=row.is_active,
    )
    return Offer(row.id, content, row.updated_at)
