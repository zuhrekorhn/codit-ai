"""Ölçüm betiklerinin isteklerini model.tried olayına çevirir.

Betikler LiteLLM'e doğrudan sorar, bu yüzden harcamaları kendiliğinden kayda girmez. Betik,
isteklerini satır satır JSON olarak bu komuta verir:
    docker compose exec -T model python -m model_service.record_script_requests < istekler.jsonl

Tutarı betik değil bu komut, sorunun sorulduğu günün fiyatıyla hesaplar. Komut tekrar çalışabilir,
usage aynı kimlikli isteği ikinci kez kaydetmez. Satırlardan biri bozuksa hiçbiri yazılmaz.
"""

import asyncio
import logging
import sys
import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import Annotated, Any

from codit_platform.db import create_engine
from codit_platform.log import configure_logging
from codit_platform.outbox import write_event
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.catalog import SqlCatalog
from model_service.adapters.tables import models, outbox
from model_service.adapters.try_events import tried_payload
from model_service.config import ModelSettings
from model_service.domain.completion import FinishReason
from model_service.domain.model_try import ModelTry, TryError
from model_service.domain.pricing import price_at
from model_service.domain.selection import CatalogModel, ReasoningEffort
from model_service.domain.usage import TokenUsage

logger = logging.getLogger(__name__)

Count = Annotated[int, Field(ge=0, strict=True)]


class Tokens(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_tokens: Count
    output_tokens: Count
    cached_input_tokens: Count = 0
    cache_write_tokens: Count = 0
    reasoning_tokens: Count | None = None


class ScriptRequest(BaseModel):
    """Betiğin yazdığı bir satır. Soru ve cevap metni alınmaz, fazladan alan reddedilir."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    run_name: Annotated[str, Field(min_length=1, max_length=80)]
    # Modelin katalogdaki kodu.
    model: str
    asked_at: AwareDatetime
    reasoning_effort: ReasoningEffort | None = None
    error: TryError | None = None
    finish_reason: FinishReason | None = None
    latency_ms: Count | None = None
    usage: Tokens | None = None
    may_be_billed: bool = True
    # Token sayısını saklamamış eski ölçümlerin tutarı, USD mikro-cent.
    known_cost: Count | None = None


class UnknownScriptModelError(Exception):
    """Katalogda böyle bir model yok ya da o gün fiyatı yoktu."""


async def record(engine: AsyncEngine, requests: Iterable[ScriptRequest]) -> int:
    """Olayları tek transaction'da yazar ve toplam tutarı döner, USD mikro-cent."""
    catalog = SqlCatalog(engine)
    found: dict[str, CatalogModel] = {}
    total = 0
    async with AsyncSession(engine) as session, session.begin():
        for request in requests:
            if request.model not in found:
                found[request.model] = await _model(session, catalog, request.model)
            payload = _payload(request, found[request.model])
            total += payload["cost"]
            await _write(session, payload, request.asked_at)
    return total


async def _model(session: AsyncSession, catalog: SqlCatalog, code: str) -> CatalogModel:
    model_id = await session.scalar(select(models.c.id).where(models.c.code == code))
    model = None if model_id is None else await catalog.model(model_id)
    if model is None:
        raise UnknownScriptModelError(code)
    return model


def _payload(request: ScriptRequest, model: CatalogModel) -> dict[str, Any]:
    price = price_at(model.prices, request.asked_at)
    if price is None:
        raise UnknownScriptModelError(request.model)
    attempt = ModelTry(
        request.id,
        model.id,
        request.reasoning_effort,
        price,
        error=request.error,
        finish_reason=None if request.error else request.finish_reason or "stop",
        usage=None if request.usage is None else TokenUsage(**request.usage.model_dump()),
        may_be_billed=request.may_be_billed,
        latency_ms=request.latency_ms,
    )
    payload = tried_payload(attempt, "script") | {"run_name": request.run_name}
    if request.usage is None and request.known_cost is not None:
        payload |= {"cost": request.known_cost, "cost_notes": []}
    return payload


async def _write(session: AsyncSession, payload: dict[str, Any], asked_at: datetime) -> None:
    event_id = await write_event(
        session, outbox, event_type="model.tried", event_version=1, payload=payload
    )
    # Olayın zamanı created_at'tir. İstek o anda değil, daha önce gitmişti.
    await session.execute(update(outbox).where(outbox.c.id == event_id).values(created_at=asked_at))


async def _run(database_url: str, lines: Iterable[str]) -> None:
    requests = [ScriptRequest.model_validate_json(line) for line in lines if line.strip()]
    engine = create_engine(database_url)
    try:
        cost = await record(engine, requests)
    finally:
        await engine.dispose()
    logger.info("script_requests.recorded", extra={"count": len(requests), "cost": cost})


def main() -> None:
    settings = ModelSettings()
    configure_logging(service="model-script-requests", level=settings.log_level)
    asyncio.run(_run(settings.database_url.get_secret_value(), sys.stdin))


if __name__ == "__main__":
    main()
