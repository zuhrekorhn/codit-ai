"""Admin'in yönettiği fiyatların PostgreSQL'deki hali (ports/managed_prices.py)."""

import dataclasses
import uuid
from datetime import datetime
from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import Row, delete, func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.managed_models import constraint_error, price_from_row
from model_service.adapters.tables import audit_logs, model_prices, models
from model_service.domain.managed_model import (
    Actor,
    InvalidFieldError,
    ModelNotFoundError,
    Price,
    PriceAmounts,
    check_price_fits,
    search_fits,
)
from model_service.domain.price_history import (
    PriceAlreadyEffectiveError,
    PriceNotFoundError,
    PriceState,
    with_states,
)


class SqlManagedPrices:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def history(self, model_id: uuid.UUID) -> list[tuple[Price, PriceState]]:
        query = (
            select(model_prices)
            .where(model_prices.c.model_id == model_id)
            .order_by(model_prices.c.valid_from.desc())
        )
        async with AsyncSession(self._engine) as session:
            await _model_of(session, model_id)
            now = (await session.execute(select(func.now()))).scalar_one()
            return with_states([price_from_row(row) for row in await session.execute(query)], now)

    async def add(
        self, actor: Actor, model_id: uuid.UUID, amounts: PriceAmounts, valid_from: datetime
    ) -> Price:
        fields = dataclasses.asdict(amounts)
        async with AsyncSession(self._engine) as session, session.begin():
            # Satır kilitlenir: arama yeteneği aynı anda açılıyorsa fiyatsız kalmasın.
            model = await _model_of(session, model_id, lock=True)
            check_price_fits(model.kind, model.gateway, amounts)
            if not search_fits(model.kind, model.provider, model.capabilities, amounts):
                raise InvalidFieldError("web_search_per_call")
            statement = insert(model_prices).values(
                id=uuid.uuid4(),
                model_id=model_id,
                valid_from=valid_from,
                created_by=actor.user_id,
                **fields,
            )
            # Aynı anda başlayan fiyat var mı diye önceden bakılmaz, kuralı veritabanı uygular.
            try:
                row = (await session.execute(statement.returning(model_prices))).one()
            except IntegrityError as error:
                raise constraint_error(error) from None
            price = price_from_row(row)
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=actor.user_id,
                actor_roles=actor.roles,
                action="model.price_created",
                target_type="model",
                target_id=str(model_id),
                after=_audited(price),
            )
            return price

    async def delete(self, actor: Actor, model_id: uuid.UUID, price_id: uuid.UUID) -> None:
        this = (model_prices.c.id == price_id, model_prices.c.model_id == model_id)
        async with AsyncSession(self._engine) as session, session.begin():
            # Başlayıp başlamadığına silme komutunun kendisi bakar. Önce okunup sonra
            # silinseydi fiyat arada başlayabilirdi.
            row = (
                await session.execute(
                    delete(model_prices)
                    .where(*this, model_prices.c.valid_from > func.now())
                    .returning(model_prices)
                )
            ).one_or_none()
            if row is None:
                exists = await session.scalar(select(model_prices.c.id).where(*this))
                raise PriceNotFoundError if exists is None else PriceAlreadyEffectiveError
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=actor.user_id,
                actor_roles=actor.roles,
                action="model.price_deleted",
                target_type="model",
                target_id=str(model_id),
                before=_audited(price_from_row(row)),
            )


def _audited(price: Price) -> dict[str, str | int | None]:
    """Hedef model olduğu için kaydın hangi fiyatla ilgili olduğu da yazılır."""
    return {
        "price_id": str(price.id),
        "valid_from": price.valid_from.isoformat(),
        **dataclasses.asdict(price.amounts),
    }


async def _model_of(
    session: AsyncSession, model_id: uuid.UUID, *, lock: bool = False
) -> Row[Any, Any, Any, Any]:
    """Fiyatın uyacağı model. Model yoksa ModelNotFoundError."""
    query = select(models.c.kind, models.c.gateway, models.c.provider, models.c.capabilities).where(
        models.c.id == model_id
    )
    row = (await session.execute(query.with_for_update(read=True) if lock else query)).one_or_none()
    if row is None:
        raise ModelNotFoundError
    return row
