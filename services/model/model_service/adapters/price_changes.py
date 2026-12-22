"""Fiyat değişikliklerinin PostgreSQL'deki hali (ports/price_changes.py)."""

import dataclasses
import uuid
from collections import defaultdict
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import Row, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.managed_models import price_from_row
from model_service.adapters.managed_prices import insert_price
from model_service.adapters.tables import model_prices, models, price_changes, price_checks
from model_service.domain.managed_model import PriceAmounts
from model_service.domain.price_change import OpenStatus, WatchedPrice
from model_service.domain.price_history import start_of

_changes = price_changes.c
_IS_OPEN = _changes.status.in_(["waiting", "asking"])
# Sahte modellerin ve fal'ın fiyatı listede yok.
_IS_WATCHED = (models.c.gateway == "litellm") & (models.c.provider != "fake")


class SqlPriceChanges:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def watched(self) -> Sequence[WatchedPrice]:
        async with AsyncSession(self._engine) as session:
            return await _watched(session)

    async def mark_checked(self, unlisted: Sequence[uuid.UUID]) -> None:
        check = {"checked_at": func.now(), "unlisted_model_ids": list(unlisted)}
        statement = upsert(price_checks).values(id=1, **check)
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(
                statement.on_conflict_do_update(index_elements=["id"], set_=check)
            )

    async def mark_same(self, watched: WatchedPrice) -> bool:
        async with self._unchanged(watched) as session:
            if session is None:
                return False
            await session.execute(
                update(model_prices)
                .where(
                    model_prices.c.id == (watched.upcoming or watched.current).id,
                    model_prices.c.listed_at.is_(None),
                )
                .values(listed_at=func.now())
            )
            await session.execute(
                update(price_changes)
                .where(_changes.model_id == watched.model_id, _IS_OPEN)
                .values(status="withdrawn", decided_at=func.now(), version=_changes.version + 1)
            )
            return True

    async def apply(
        self,
        watched: WatchedPrice,
        listed: PriceAmounts,
        second: PriceAmounts | None,
        *,
        is_confirmed: bool,
    ) -> bool:
        async with self._unchanged(watched) as session:
            if session is None:
                return False
            now = (await session.execute(select(func.now()))).scalar_one()
            price = await insert_price(session, None, watched.model_id, listed, start_of(None, now))
            values = _values(watched, listed, second) | {
                "status": "applied",
                "new_price_id": price.id,
                "is_confirmed": is_confirmed,
                "decided_at": now,
            }
            await _write(session, watched, values)
            return True

    async def hold(
        self,
        watched: WatchedPrice,
        listed: PriceAmounts,
        second: PriceAmounts | None,
        status: OpenStatus,
    ) -> bool:
        async with self._unchanged(watched) as session:
            if session is None:
                return False
            await _write(session, watched, _values(watched, listed, second) | {"status": status})
            return True

    @asynccontextmanager
    async def _unchanged(self, watched: WatchedPrice) -> AsyncGenerator[AsyncSession | None]:
        """Modeli kilitler. Okunduğundan beri fiyatı ya da kararı değiştiyse None verir."""
        async with AsyncSession(self._engine) as session, session.begin():
            this = models.c.id == watched.model_id
            await session.execute(select(models.c.id).where(this).with_for_update())
            yield session if await _watched(session, watched.model_id) == [watched] else None


async def _write(session: AsyncSession, watched: WatchedPrice, values: dict[str, Any]) -> None:
    """Açık satır varsa onu değiştirir, yoksa yenisini açar.

    Tutar ya da durum değiştiyse sürüm artar ve "Gördüm" işareti kalkar, yönetici yeni hali de
    görür. Yalnızca ikinci kaynağın tutarı değiştiyse işaret kalır.
    """
    query = select(price_changes).where(_changes.model_id == watched.model_id, _IS_OPEN)
    row = (await session.execute(query)).one_or_none()
    if row is None:
        await session.execute(insert(price_changes).values(model_id=watched.model_id, **values))
        return
    if any(
        getattr(row, name) != values[name] for name in ("status", "old_price_id", "new_amounts")
    ):
        values |= {"version": row.version + 1, "seen_at": None, "seen_by": None}
    await session.execute(update(price_changes).where(_changes.id == row.id).values(values))


def _values(
    watched: WatchedPrice, listed: PriceAmounts, second: PriceAmounts | None
) -> dict[str, Any]:
    return {
        "old_price_id": watched.current.id,
        "old_amounts": dataclasses.asdict(watched.current.amounts),
        "new_amounts": dataclasses.asdict(listed),
        "second_amounts": None if second is None else dataclasses.asdict(second),
    }


async def _watched(session: AsyncSession, model_id: uuid.UUID | None = None) -> list[WatchedPrice]:
    """Fiyatlar ve değişiklikler az, hepsi okunur."""
    chosen = select(
        models.c.id, models.c.provider, models.c.gateway_model_name, models.c.kind
    ).where(_IS_WATCHED)
    if model_id is not None:
        chosen = chosen.where(models.c.id == model_id)
    rows = (await session.execute(chosen.order_by(models.c.code))).all()
    ids = [row.id for row in rows]
    prices: dict[uuid.UUID, list[Row[Any]]] = defaultdict(list)
    started = (model_prices.c.valid_from <= func.now()).label("has_started")
    price_query = (
        select(model_prices, started)
        .where(model_prices.c.model_id.in_(ids))
        .order_by(model_prices.c.valid_from.desc())
    )
    for price in await session.execute(price_query):
        prices[price.model_id].append(price)
    changes: dict[uuid.UUID, list[Row[Any]]] = defaultdict(list)
    change_query = (
        select(price_changes)
        .where(_changes.model_id.in_(ids))
        .order_by(_changes.first_seen_at.desc(), _changes.id.desc())
    )
    for change in await session.execute(change_query):
        changes[change.model_id].append(change)
    return [_of(row, prices[row.id], changes[row.id]) for row in rows]


def _of(
    model: Row[Any, Any, Any, Any], prices: list[Row[Any]], changes: list[Row[Any]]
) -> WatchedPrice:
    """prices ve changes en yeniden eskiye sıralıdır."""
    # Model ilk fiyatıyla birlikte yazılır, bu yüzden başlamış bir fiyatı hep vardır.
    started = [price for price in prices if price.has_started]
    waiting = [price for price in prices if not price.has_started]
    current = started[0]
    unconfirmed = {change.new_price_id for change in changes if not change.is_confirmed}
    confirmed = next((price for price in started if price.id not in unconfirmed), started[-1])
    rejected = next(
        (
            change.new_amounts
            for change in changes
            if change.status == "rejected" and change.old_price_id == current.id
        ),
        None,
    )
    return WatchedPrice(
        model_id=model.id,
        provider=model.provider,
        gateway_model_name=model.gateway_model_name,
        kind=model.kind,
        current=price_from_row(current),
        # İleri tarihli birkaç fiyat varsa listeyle en son başlayacak olan karşılaştırılır.
        upcoming=price_from_row(waiting[0]) if waiting else None,
        was_same=current.listed_at is not None,
        confirmed=price_from_row(confirmed).amounts,
        rejected=None if rejected is None else PriceAmounts(**rejected),
        open_since=next(
            (change.first_seen_at for change in changes if change.decided_at is None), None
        ),
    )
