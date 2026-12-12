"""Kataloğun PostgreSQL'den okunması (ports/catalog.py arayüzünün gerçek hali)."""

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import model_prices, models, routing_rules
from model_service.domain.pricing import TokenPrice
from model_service.domain.selection import CatalogModel, RoutingRule


class SqlCatalog:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def model(self, model_id: uuid.UUID) -> CatalogModel | None:
        async with AsyncSession(self._engine) as session:
            return (await _load(session, [model_id])).get(model_id)

    async def rule(self, task_type: str) -> RoutingRule | None:
        query = select(routing_rules.c.primary_model_id, routing_rules.c.fallback_model_id)
        async with AsyncSession(self._engine) as session:
            rule = (
                await session.execute(query.where(routing_rules.c.task_type == task_type))
            ).one_or_none()
            if rule is None:
                return None
            primary_id, fallback_id = rule
            wanted = [primary_id] if fallback_id is None else [primary_id, fallback_id]
            found = await _load(session, wanted)
            # Modeller silinmez ve FK var, yani kuraldaki modeller her zaman bulunur.
            return RoutingRule(
                found[primary_id], None if fallback_id is None else found[fallback_id]
            )


async def _load(session: AsyncSession, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, CatalogModel]:
    """Modelleri token fiyatlarıyla getirir. Birim fiyatları (görsel, video) alınmaz."""
    ids = list(ids)
    prices: dict[uuid.UUID, list[TokenPrice]] = {model_id: [] for model_id in ids}
    price_rows = await session.execute(
        select(
            model_prices.c.model_id,
            model_prices.c.input_per_mtok,
            model_prices.c.output_per_mtok,
            model_prices.c.cache_read_per_mtok,
            model_prices.c.cache_write_per_mtok,
            model_prices.c.valid_from,
        ).where(model_prices.c.model_id.in_(ids), model_prices.c.unit.is_(None))
    )
    for model_id, *price in price_rows:
        prices[model_id].append(TokenPrice(*price))
    rows = await session.execute(select(models).where(models.c.id.in_(ids)))
    return {
        row.id: CatalogModel(
            id=row.id,
            kind=row.kind,
            status=row.status,
            gateway_model_name=row.gateway_model_name,
            context_window=row.context_window,
            max_output_tokens=row.max_output_tokens,
            prices=tuple(prices[row.id]),
        )
        for row in rows
    }
