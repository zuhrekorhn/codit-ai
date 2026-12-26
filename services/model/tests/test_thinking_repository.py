"""Düşünme sayılarının gerçek PostgreSQL'de toplanması ve ortalamanın katalogdan okunması."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from codit_platform.db import create_engine
from sqlalchemy import Engine, insert, select, text, update
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.ext.asyncio import AsyncEngine

from model_service.adapters.catalog import SqlCatalog
from model_service.adapters.managed_models import SqlManagedModels
from model_service.adapters.tables import (
    eval_answers,
    eval_runs,
    metadata,
    model_prices,
    models,
    system_prompts,
    thinking_daily,
)
from model_service.adapters.thinking_counts import SqlThinkingCounts
from model_service.domain.managed_model import ThinkingAverage
from model_service.ports.thinking_counts import ThinkingCountsUnavailableError
from model_service.seed import FAKE_MODEL_ID, seed

pytestmark = pytest.mark.anyio
PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    """Başlangıç verisi. Sahte model `low` ayarında düşünüyor."""
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
        await connection.run_sync(seed)
        await connection.execute(
            update(models).where(models.c.id == FAKE_MODEL_ID).values(reasoning_effort="low")
        )
    yield engine
    await engine.dispose()


def _today() -> date:
    return datetime.now(ZoneInfo("Europe/Istanbul")).date()


async def _day(
    engine: AsyncEngine, answers: int, tokens: int, days_ago: int = 0, effort: str = "low"
) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            insert(thinking_daily).values(
                model_id=FAKE_MODEL_ID,
                reasoning_effort=effort,
                day=_today() - timedelta(days=days_ago),
                answer_count=answers,
                thinking_tokens=tokens,
            )
        )


async def _average(engine: AsyncEngine) -> int | None:
    model = await SqlCatalog(engine).model(FAKE_MODEL_ID)
    assert model is not None
    return model.average_thinking


async def _eval(engine: AsyncEngine, answers: int, tokens: int, **run: Any) -> None:
    now = datetime.now(UTC)
    async with engine.begin() as connection:
        price = await connection.scalar(
            select(model_prices.c.id).where(model_prices.c.model_id == FAKE_MODEL_ID).limit(1)
        )
        version = await connection.scalar(select(system_prompts.c.version).limit(1))
        run_id = uuid.uuid4()
        values = {
            "id": run_id,
            "eval_set": "tr-general-v1",
            "set_digest": "x",
            "question_count": answers,
            "model_id": FAKE_MODEL_ID,
            "gateway_model_name": "fake-chat",
            "price_id": price,
            "reasoning_effort": "low",
            "system_prompt_version": version,
            "max_cost": 1,
            "status": "completed",
            "idempotency_key": uuid.uuid4(),
            "request_hash": "x",
            "created_by": uuid.uuid4(),
            "finished_at": now,
        }
        await connection.execute(insert(eval_runs).values(values | run))
        await connection.execute(
            insert(eval_answers),
            [
                {
                    "run_id": run_id,
                    "question_id": str(number),
                    "status": "answered",
                    "attempts": 1,
                    "answer": "x",
                    "reasoning_tokens": tokens,
                    "cost": 0,
                    "asked_at": now,
                    "finished_at": now,
                }
                for number in range(answers)
            ],
        )


async def test_ayni_andaki_cevaplar_tek_satirda_toplanir(engine: AsyncEngine) -> None:
    counts = SqlThinkingCounts(engine)

    await asyncio.gather(*(counts.add(FAKE_MODEL_ID, "low", 10) for _ in range(20)))
    await counts.add(FAKE_MODEL_ID, "medium", 500)

    async with engine.connect() as connection:
        rows = (await connection.execute(select(thinking_daily))).all()
    assert {tuple(row) for row in rows} == {
        (FAKE_MODEL_ID, "low", _today(), 20, 200),
        (FAKE_MODEL_ID, "medium", _today(), 1, 500),
    }
    # Diğer ayarın 500'ü karışmaz.
    assert await _average(engine) == 10


async def test_yazilamayan_sayi_portun_hatasini_verir(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(text("DROP TABLE tbl_thinking_daily"))

    with pytest.raises(ThinkingCountsUnavailableError):
        await SqlThinkingCounts(engine).add(FAKE_MODEL_ID, "low", 10)


async def test_yirmi_cevaptan_once_ortalama_yoktur(engine: AsyncEngine) -> None:
    await _day(engine, 19, 1_900)
    assert await _average(engine) is None

    await SqlThinkingCounts(engine).add(FAKE_MODEL_ID, "low", 100)
    assert await _average(engine) == 100


async def test_son_otuz_gun_yeterliyse_eski_cevaplar_sayilmaz(engine: AsyncEngine) -> None:
    await _day(engine, 20, 200, days_ago=29)
    await _day(engine, 1_000, 900_000, days_ago=30)

    assert await _average(engine) == 10


async def test_son_otuz_gun_yetmezse_butun_cevaplara_bakilir(engine: AsyncEngine) -> None:
    await _day(engine, 10, 100)
    await _day(engine, 10, 300, days_ago=30)

    assert await _average(engine) == 20


async def test_cevap_yetmezse_soru_setine_bakilir(engine: AsyncEngine) -> None:
    await _day(engine, 19, 1_900)
    await _eval(engine, 12, 30)
    # Başka ayarın ve eski geçit adının cevapları sayılmaz.
    await _eval(engine, 50, 900, reasoning_effort="medium")
    await _eval(engine, 50, 900, gateway_model_name="eski-ad")
    assert await _average(engine) is None

    await _eval(engine, 8, 30)
    assert await _average(engine) == 30


async def test_sinavda_bildirilmeyen_dusunme_sayilmaz(engine: AsyncEngine) -> None:
    await _eval(engine, 20, 30)
    async with engine.begin() as connection:
        await connection.execute(
            update(eval_answers)
            .where(eval_answers.c.question_id == "0")
            .values(reasoning_tokens=None)
        )

    assert await _average(engine) is None


async def _shown(engine: AsyncEngine) -> ThinkingAverage | None:
    return (await SqlManagedModels(engine).get(FAKE_MODEL_ID)).thinking


async def test_panel_ortalamayi_alindigi_cevap_sayisiyla_gosterir(engine: AsyncEngine) -> None:
    assert await _shown(engine) == ThinkingAverage(None, 0)

    await _day(engine, 19, 1_900)
    assert await _shown(engine) == ThinkingAverage(None, 19)

    await _eval(engine, 25, 30)
    assert await _shown(engine) == ThinkingAverage(30, 25)

    # Eski günle birlikte 20'yi geçer, soru setine artık bakılmaz.
    await _day(engine, 1, 300, days_ago=40)
    assert await _shown(engine) == ThinkingAverage(110, 20)

    await _day(engine, 5, 100, days_ago=1)
    assert await _shown(engine) == ThinkingAverage(83, 24)


@pytest.mark.parametrize("effort", ["none", None])
async def test_dusunmeyen_modelin_ortalamasi_gosterilmez(
    engine: AsyncEngine, effort: str | None
) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            update(models).where(models.c.id == FAKE_MODEL_ID).values(reasoning_effort=effort)
        )

    assert await _shown(engine) is None


@pytest.fixture
def old_catalog(monkeypatch: pytest.MonkeyPatch, empty_database_url: str) -> Iterator[Engine]:
    """Tablo eklenmeden önceki veritabanı."""
    monkeypatch.setenv("MODEL_DATABASE_URL", empty_database_url)
    command.upgrade(Config(toml_file=PYPROJECT), "9b3f6a1d52c8")
    engine = create_sync_engine(empty_database_url)
    yield engine
    engine.dispose()


def test_migration_sinavda_olculen_degerleri_katalogdaki_modellere_yazar(
    old_catalog: Engine,
) -> None:
    names = ["openai/gpt-6.1-terra", "gpt-6-luna", "baska-model"]
    ids = {name: uuid.uuid4() for name in names}
    with old_catalog.begin() as connection:
        for name, model_id in ids.items():
            connection.execute(
                insert(models).values(
                    id=model_id,
                    code=name,
                    display_name=name,
                    provider="openai",
                    gateway="litellm",
                    gateway_model_name=name,
                    kind="text",
                    capabilities=[],
                    context_window=100_000,
                    max_output_tokens=4_096,
                    status="active",
                )
            )

    command.upgrade(Config(toml_file=PYPROJECT), "head")

    with old_catalog.connect() as connection:
        rows = connection.execute(select(thinking_daily)).all()
    assert {tuple(row) for row in rows} == {
        (ids["gpt-6-luna"], "low", date(2026, 12, 17), 200, 15_000),
        (ids["openai/gpt-6.1-terra"], "low", date(2026, 12, 17), 200, 7_600),
        (ids["openai/gpt-6.1-terra"], "medium", date(2026, 12, 17), 15, 3_540),
    }
