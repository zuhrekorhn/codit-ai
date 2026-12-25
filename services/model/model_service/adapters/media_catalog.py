"""Görsel tahmini için kataloğun PostgreSQL'den okunması (ports/media_catalog.py).

SqlCatalog birim fiyatlarını okumaz, bu yüzden görsel ayrı okunur.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from model_service.adapters.managed_models import image_option_from_row, price_from_row
from model_service.adapters.tables import model_image_options, model_prices, models, routing_rules
from model_service.domain.image_options import OptionKey
from model_service.domain.media_cost import MediaModel


class SqlMediaCatalog:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def rule_model_id(self, task_type: str) -> uuid.UUID | None:
        query = select(routing_rules.c.primary_model_id).where(
            routing_rules.c.task_type == task_type
        )
        async with self._engine.connect() as connection:
            return (await connection.execute(query)).scalar_one_or_none()

    async def model(self, model_id: uuid.UUID, key: OptionKey) -> MediaModel | None:
        aspect, quality = key
        columns = (
            models.c.id,
            models.c.provider,
            models.c.gateway_model_name,
            models.c.kind,
            models.c.status,
        )
        price = (
            select(model_prices)
            .where(model_prices.c.model_id == model_id, model_prices.c.valid_from <= func.now())
            .order_by(model_prices.c.valid_from.desc())
            .limit(1)
        )
        option = select(model_image_options).where(
            model_image_options.c.model_id == model_id,
            model_image_options.c.aspect == aspect,
            model_image_options.c.quality == quality,
        )
        async with self._engine.connect() as connection:
            row = (
                await connection.execute(select(*columns).where(models.c.id == model_id))
            ).first()
            if row is None:
                return None
            price_row = (await connection.execute(price)).first()
            option_row = (await connection.execute(option)).first()
        return MediaModel(
            id=row.id,
            provider=row.provider,
            gateway_model_name=row.gateway_model_name,
            kind=row.kind,
            status=row.status,
            price=None if price_row is None else price_from_row(price_row).amounts,
            option=None if option_row is None else image_option_from_row(option_row),
        )
