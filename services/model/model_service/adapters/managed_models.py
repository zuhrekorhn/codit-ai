"""Admin'in yönettiği modellerin PostgreSQL'deki hali (ports/managed_models.py)."""

import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import ColumnElement, Row, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import model_prices, models, routing_rules
from model_service.domain.managed_model import (
    ManagedModel,
    ModelNotFoundError,
    Price,
    PriceAmounts,
)
from model_service.domain.selection import ModelKind, ModelStatus


class SqlManagedModels:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def all(
        self, *, status: ModelStatus | None, kind: ModelKind | None
    ) -> list[ManagedModel]:
        filters = []
        if status is not None:
            filters.append(models.c.status == status)
        if kind is not None:
            filters.append(models.c.kind == kind)
        async with AsyncSession(self._engine) as session:
            return await _load(session, *filters)

    async def get(self, model_id: uuid.UUID) -> ManagedModel:
        async with AsyncSession(self._engine) as session:
            return await _load_one(session, model_id)


async def _load_one(session: AsyncSession, model_id: uuid.UUID) -> ManagedModel:
    found = await _load(session, models.c.id == model_id)
    if not found:
        raise ModelNotFoundError
    return found[0]


async def _load(session: AsyncSession, *filters: ColumnElement[bool]) -> list[ManagedModel]:
    rows = (await session.execute(select(models).where(*filters).order_by(models.c.code))).all()
    ids = [row.id for row in rows]
    prices = await _current_prices(session, ids)
    rules = await _rules(session)
    # Model ilk fiyatıyla birlikte yazılır, bu yüzden her modelin başlamış bir fiyatı vardır.
    return [_model(row, prices[row.id], tuple(rules[row.id])) for row in rows]


async def _current_prices(session: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, Price]:
    """Her modelin başlamış fiyatlarından en yenisi."""
    query = (
        select(model_prices)
        .distinct(model_prices.c.model_id)
        .where(model_prices.c.model_id.in_(ids), model_prices.c.valid_from <= func.now())
        .order_by(model_prices.c.model_id, model_prices.c.valid_from.desc())
    )
    return {row.model_id: _price(row) for row in await session.execute(query)}


async def _rules(session: AsyncSession) -> dict[uuid.UUID, list[str]]:
    """Model kimliği ve onu kullanan kuralların görev türleri. Kural sayısı azdır, hepsi okunur."""
    used: dict[uuid.UUID, list[str]] = defaultdict(list)
    for row in await session.execute(select(routing_rules).order_by(routing_rules.c.task_type)):
        used[row.primary_model_id].append(row.task_type)
        if row.fallback_model_id is not None:
            used[row.fallback_model_id].append(row.task_type)
    return used


def _price(row: Row[Any]) -> Price:
    return Price(
        id=row.id,
        model_id=row.model_id,
        amounts=PriceAmounts(
            input_per_mtok=row.input_per_mtok,
            output_per_mtok=row.output_per_mtok,
            cache_read_per_mtok=row.cache_read_per_mtok,
            cache_write_per_mtok=row.cache_write_per_mtok,
            unit=row.unit,
            unit_price=row.unit_price,
        ),
        valid_from=row.valid_from,
        created_by=row.created_by,
        created_at=row.created_at,
    )


def _model(row: Row[Any], price: Price, used_in_rules: tuple[str, ...]) -> ManagedModel:
    return ManagedModel(
        id=row.id,
        code=row.code,
        display_name=row.display_name,
        provider=row.provider,
        gateway=row.gateway,
        gateway_model_name=row.gateway_model_name,
        kind=row.kind,
        capabilities=tuple(row.capabilities),
        context_window=row.context_window,
        max_output_tokens=row.max_output_tokens,
        status=row.status,
        current_price=price,
        used_in_rules=used_in_rules,
        created_at=row.created_at,
        updated_at=row.updated_at,
        activated_at=row.activated_at,
        deactivated_at=row.deactivated_at,
    )
