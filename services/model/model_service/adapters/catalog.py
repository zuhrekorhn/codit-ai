"""Kataloğun PostgreSQL'den okunması (ports/catalog.py arayüzünün gerçek hali)."""

import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import model_prices, models, routing_rules
from model_service.adapters.thinking_counts import average_thinking
from model_service.domain.managed_model import VISION, WEB_SEARCH
from model_service.domain.pricing import LongInputPrice, TokenPrice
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
        select(model_prices).where(model_prices.c.model_id.in_(ids), model_prices.c.unit.is_(None))
    )
    for row in price_rows:
        prices[row.model_id].append(_price(row))
    rows = await session.execute(select(models, average_thinking()).where(models.c.id.in_(ids)))
    return {
        row.id: CatalogModel(
            id=row.id,
            provider=row.provider,
            kind=row.kind,
            status=row.status,
            gateway_model_name=row.gateway_model_name,
            context_window=row.context_window,
            max_output_tokens=row.max_output_tokens,
            reasoning_effort=row.reasoning_effort,
            prices=tuple(prices[row.id]),
            can_search=WEB_SEARCH in row.capabilities,
            has_vision=VISION in row.capabilities,
            average_thinking=row.average_thinking,
        )
        for row in rows
    }


def _price(row: Row[Any]) -> TokenPrice:
    long = None
    if row.long_above_tokens is not None:
        long = LongInputPrice(
            row.long_above_tokens,
            row.long_input_per_mtok,
            row.long_output_per_mtok,
            row.long_cache_read_per_mtok,
            row.long_cache_write_per_mtok,
        )
    return TokenPrice(
        row.input_per_mtok,
        row.output_per_mtok,
        row.cache_read_per_mtok,
        row.cache_write_per_mtok,
        row.valid_from,
        long,
        row.web_search_per_call,
    )
