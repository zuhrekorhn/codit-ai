"""Ölçüm betiklerinin isteklerinin olaya çevrilmesi, gerçek PostgreSQL ile."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from codit_platform.db import create_engine
from jsonschema import Draft202012Validator
from pydantic import ValidationError
from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncEngine

from model_service.adapters.tables import metadata, models, outbox
from model_service.record_script_requests import ScriptRequest, UnknownScriptModelError, record
from model_service.seed import FAKE_MODEL_ID, seed

pytestmark = pytest.mark.anyio
EVENT = Path(__file__).parents[3] / "contracts/events/model.tried.v1.json"
ASKED_AT = datetime(2026, 12, 22, 9, 30, tzinfo=UTC)


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def catalog(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
        await connection.run_sync(seed)
    yield engine
    await engine.dispose()


async def _request(engine: AsyncEngine, **changes: Any) -> ScriptRequest:
    async with engine.connect() as connection:
        code = await connection.scalar(select(models.c.code).where(models.c.id == FAKE_MODEL_ID))
    values = {
        "id": str(uuid.uuid4()),
        "run_name": "Uzun sohbet",
        "model": code,
        "asked_at": ASKED_AT.isoformat(),
        "reasoning_effort": "low",
        "latency_ms": 900,
        "usage": {"input_tokens": 1_000, "output_tokens": 100, "reasoning_tokens": 60},
    }
    return ScriptRequest.model_validate_json(json.dumps(values | changes))


async def _events(engine: AsyncEngine) -> list[Row[Any]]:
    """Yazılan olaylar, içerikleri sözleşmeye uyduğu denetlenerek."""
    schema = json.loads(EVENT.read_text(encoding="utf-8"))["properties"]["payload"]
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    async with engine.connect() as connection:
        rows = list((await connection.execute(select(outbox))).all())
    for row in rows:
        validator.validate(row.payload)
    return rows


async def test_istek_soruldugu_anla_ve_katalogdaki_fiyatla_yazilir(catalog: AsyncEngine) -> None:
    total = await record(catalog, [await _request(catalog)])

    (event,) = await _events(catalog)
    assert event.created_at == ASKED_AT
    assert (event.payload["purpose"], event.payload["run_name"]) == ("script", "Uzun sohbet")
    price = event.payload["input_per_mtok"], event.payload["output_per_mtok"]
    assert event.payload["cost"] == total == (1_000 * price[0] + 100 * price[1]) // 1_000_000 > 0


async def test_tutari_ogrenilemeyen_istek_bilinmiyor_yazilir(catalog: AsyncEngine) -> None:
    await record(catalog, [await _request(catalog, usage=None, error="provider_error")])

    (event,) = await _events(catalog)
    assert (event.payload["cost"], event.payload["cost_notes"]) == (0, ["cost_unknown"])


async def test_eski_olcumun_bilinen_tutari_aynen_yazilir(catalog: AsyncEngine) -> None:
    await record(catalog, [await _request(catalog, usage=None, known_cost=70)])

    (event,) = await _events(catalog)
    assert (event.payload["cost"], event.payload["cost_notes"]) == (70, [])


async def test_bir_satir_bozuksa_hicbiri_yazilmaz(catalog: AsyncEngine) -> None:
    requests = [await _request(catalog), await _request(catalog, model="yok")]

    with pytest.raises(UnknownScriptModelError):
        await record(catalog, requests)

    assert await _events(catalog) == []


async def test_soru_metni_kabul_edilmez(catalog: AsyncEngine) -> None:
    with pytest.raises(ValidationError):
        await _request(catalog, answer="gizli")
