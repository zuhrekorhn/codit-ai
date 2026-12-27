"""Satılacak şeylerin PostgreSQL'deki menüsü (ports/offers.py)."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import Row, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from billing_service.adapters.credit_rate import check_rate
from billing_service.adapters.tables import audit_logs, credit_rate, plans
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


class SqlPlans:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def read(self) -> Menu:
        async with self._engine.connect() as connection:
            rate = (await connection.execute(select(credit_rate.c.credits_per_usd))).scalar_one()
            query = select(plans).order_by(plans.c.price_usd_cents, plans.c.name)
            return Menu([_offer(row) for row in await connection.execute(query)], rate)

    async def add(self, actor: Actor, content: OfferContent, seen_rate: CreditsPerUsd) -> Offer:
        async with self._saving(seen_rate) as session:
            statement = insert(plans).values(_values(content)).returning(plans)
            offer = _offer((await session.execute(statement)).one())
            await _audit(session, actor, "plan.created", offer)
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
        async with self._saving(seen_rate) as session:
            query = select(plans).where(plans.c.id == offer_id).with_for_update()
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
                update(plans)
                .where(plans.c.id == offer_id)
                .values(_values(content) | {"updated_at": func.now()})
                .returning(plans)
            )
            offer = _offer((await session.execute(statement)).one())
            await _audit(session, actor, "plan.updated", offer, before)
            return offer

    @asynccontextmanager
    async def _saving(self, seen_rate: CreditsPerUsd) -> AsyncIterator[AsyncSession]:
        try:
            async with AsyncSession(self._engine) as session, session.begin():
                await check_rate(await session.connection(), seen_rate)
                yield session
        except IntegrityError as error:
            constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
            if constraint != "uq_tbl_plans_name":
                raise
            raise OfferNameTakenError from None


async def _audit(
    session: AsyncSession, actor: Actor, action: str, offer: Offer, before: Offer | None = None
) -> None:
    await write_audit_log(
        session,
        audit_logs,
        actor_user_id=actor.user_id,
        actor_roles=actor.roles,
        action=action,
        target_type="plan",
        target_id=str(offer.id),
        before=None if before is None else _values(before.content),
        after=_values(offer.content),
    )


def _values(content: OfferContent) -> dict[str, Any]:
    return {
        "name": content.name,
        "price_usd_cents": content.price_usd_cents,
        "millicredits": content.millicredits,
        "features": list(content.features),
        "is_active": content.is_active,
    }


def _offer(row: Row[Any]) -> Offer:
    content = OfferContent(
        name=row.name,
        price_usd_cents=row.price_usd_cents,
        millicredits=row.millicredits,
        features=tuple(row.features),
        is_active=row.is_active,
    )
    return Offer(row.id, content, row.updated_at)
