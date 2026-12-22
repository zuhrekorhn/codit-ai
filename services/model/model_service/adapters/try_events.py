"""Denemelerin harcama olayları: model.tried, tbl_outbox'ta (ports/try_events.py)."""

import logging
from datetime import timedelta
from typing import Any, Literal

from codit_platform.outbox import write_event
from sqlalchemy import func, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import outbox
from model_service.domain.model_try import ModelTry

logger = logging.getLogger(__name__)

# Olay sonucu bu kadar bekler. Denemenin en uzun süresinden (try_model.py'deki süre sınırları)
# uzun olmalı.
RESULT_HOLD = timedelta(minutes=2)


class SqlTryEvents:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def start(self, attempt: ModelTry) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            await write_event(
                session,
                outbox,
                event_type="model.tried",
                event_version=1,
                payload=tried_payload(attempt, "try"),
                hold=RESULT_HOLD,
            )

    async def finish(self, attempt: ModelTry) -> None:
        query = (
            update(outbox)
            .where(
                outbox.c.event_type == "model.tried",
                outbox.c.payload["try_id"].astext == str(attempt.id),
                # Denenmiş olay RabbitMQ'ya ulaşmış olabilir, içeriği artık değiştirilemez.
                outbox.c.published_at.is_(None),
                outbox.c.attempts == 0,
            )
            .values(payload=tried_payload(attempt, "try"), next_attempt_at=func.now())
            .returning(outbox.c.id)
        )
        try:
            async with AsyncSession(self._engine) as session, session.begin():
                written = (await session.execute(query)).one_or_none() is not None
        except SQLAlchemyError:
            logger.exception("model.try_result_not_saved", extra={"try_id": str(attempt.id)})
            return
        if not written:
            logger.error("model.try_result_too_late", extra={"try_id": str(attempt.id)})


class SqlRouteEvents:
    """Görsel isteği kontrolünün olayı (ports/route_events.py). Kontrol bittikten sonra yazılır.

    Servis arada çökerse olay hiç yazılmaz. Kaybolan tutar dolarının on binde birinden azdır,
    önceden yazmak ise her mesajı biraz daha bekletirdi.
    """

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def record(self, attempt: ModelTry) -> None:
        try:
            async with AsyncSession(self._engine) as session, session.begin():
                await write_event(
                    session,
                    outbox,
                    event_type="model.tried",
                    event_version=1,
                    payload=tried_payload(attempt, "route"),
                )
        except SQLAlchemyError:
            logger.exception("image_request.not_saved", extra={"try_id": str(attempt.id)})


def tried_payload(attempt: ModelTry, purpose: Literal["try", "eval", "route"]) -> dict[str, Any]:
    """Soru ve cevap metni ile denemeyi kimin yaptığı olaya yazılmaz."""
    usage = attempt.usage
    price = None if usage is None else attempt.price.for_input(usage.input_tokens)
    return {
        "try_id": str(attempt.id),
        "model_id": str(attempt.model_id),
        "purpose": purpose,
        "error_code": attempt.error,
        "finish_reason": attempt.finish_reason,
        "cost": attempt.cost or 0,
        "cost_notes": list(attempt.cost_notes),
        "usage_estimated": usage is not None
        and (usage.counted_by_gateway or usage.estimated_from_catalog),
        "latency_ms": attempt.latency_ms,
        "input_tokens": usage and usage.input_tokens,
        "output_tokens": usage and usage.output_tokens,
        "cached_input_tokens": usage and usage.cached_input_tokens,
        "cache_write_tokens": usage and usage.cache_write_tokens,
        "input_per_mtok": price and price.input_per_mtok,
        "output_per_mtok": price and price.output_per_mtok,
        "cache_read_per_mtok": price and price.cache_read_per_mtok,
        "cache_write_per_mtok": price and price.cache_write_per_mtok,
        "reasoning_effort": attempt.reasoning_effort,
        "reasoning_tokens": usage and usage.reasoning_tokens,
    }
