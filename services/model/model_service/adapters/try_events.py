"""Denemelerin harcama olayları: model.tried, tbl_outbox'ta (ports/try_events.py)."""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from codit_platform.outbox import write_event
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.eval_runs import read_spending
from model_service.adapters.tables import model_tries, models, outbox
from model_service.domain.eval_run import check_budget, month_start
from model_service.domain.model_try import ModelTry

logger = logging.getLogger(__name__)

Purpose = Literal["try", "eval", "route", "summary", "script"]

# Olay sonucu bu kadar bekler. Denemenin en uzun süresinden (try_model.py'deki süre sınırları)
# uzun olmalı.
RESULT_HOLD = timedelta(minutes=2)
# Tutarlar yalnızca içinde bulunulan ay için okunur.
TRIES_KEPT_FOR = timedelta(days=62)


class SqlTryEvents:
    """monthly_limit soru setleriyle ortak aylık sınırdır, USD mikro-cent."""

    def __init__(self, engine: AsyncEngine, monthly_limit: int) -> None:
        self._engine = engine
        self._monthly_limit = monthly_limit

    async def start(self, attempt: ModelTry) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            if await _is_real(session, attempt):
                # Denemenin tutarı baştan bilinmez. Birkaç sent olduğu için yer kaldıysa geçer.
                spending = await read_spending(session, month_start(datetime.now(UTC)))
                check_budget(spending, 1, self._monthly_limit)
            await _write(session, attempt, "try")

    async def finish(self, attempt: ModelTry) -> None:
        await _finish(self._engine, attempt, "try")


class SqlSummaryEvents:
    """Sohbet özetinin olayı. Kullanıcının mesajıyla başladığı için aylık deneme sınırına bakılmaz,
    tutarını billing günlük sınıra ekler (ADR 0020)."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def start(self, attempt: ModelTry) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            await _write(session, attempt, "summary")

    async def finish(self, attempt: ModelTry) -> None:
        await _finish(self._engine, attempt, "summary")


async def _write(session: AsyncSession, attempt: ModelTry, purpose: Purpose) -> None:
    await write_event(
        session,
        outbox,
        event_type="model.tried",
        event_version=1,
        payload=tried_payload(attempt, purpose),
        hold=RESULT_HOLD,
    )


async def _finish(engine: AsyncEngine, attempt: ModelTry, purpose: Purpose) -> None:
    query = (
        update(outbox)
        .where(
            outbox.c.event_type == "model.tried",
            outbox.c.payload["try_id"].astext == str(attempt.id),
            # Denenmiş olay RabbitMQ'ya ulaşmış olabilir, içeriği artık değiştirilemez.
            outbox.c.published_at.is_(None),
            outbox.c.attempts == 0,
        )
        .values(payload=tried_payload(attempt, purpose), next_attempt_at=func.now())
        .returning(outbox.c.id)
    )
    try:
        async with AsyncSession(engine) as session, session.begin():
            written = (await session.execute(query)).one_or_none() is not None
            if purpose == "try" and attempt.cost and await _is_real(session, attempt):
                await session.execute(insert(model_tries).values(id=attempt.id, cost=attempt.cost))
    except SQLAlchemyError:
        logger.exception("model.try_result_not_saved", extra={"try_id": str(attempt.id)})
        return
    if not written:
        logger.error("model.try_result_too_late", extra={"try_id": str(attempt.id)})


async def _is_real(session: AsyncSession, attempt: ModelTry) -> bool:
    """Sahte modelin tutarı gerçek para değildir."""
    query = select(models.c.provider).where(models.c.id == attempt.model_id)
    provider: str = (await session.execute(query)).scalar_one()
    return provider != "fake"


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


def tried_payload(attempt: ModelTry, purpose: Purpose) -> dict[str, Any]:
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
        **_key_costs(attempt),
    }


def _key_costs(attempt: ModelTry) -> dict[str, Any]:
    if attempt.key_id is None or not attempt.cost:
        return {}
    return {"key_costs": [{"key_id": str(attempt.key_id), "cost": attempt.cost}]}
