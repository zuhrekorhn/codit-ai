"""Fiyat değişikliklerinin kaydı, gerçek PostgreSQL ile."""

import asyncio
import dataclasses
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from codit_platform.db import create_engine
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from model_service.adapters.managed_prices import SqlManagedPrices
from model_service.adapters.price_changes import SqlPriceChanges
from model_service.adapters.tables import (
    audit_logs,
    metadata,
    model_prices,
    models,
    price_changes,
    price_checks,
)
from model_service.domain.managed_model import SYSTEM_USER_ID, Actor, PriceAmounts
from model_service.domain.price_change import WatchedPrice
from model_service.seed import seed

pytestmark = pytest.mark.anyio

MODEL_ID, FIRST_PRICE = uuid.uuid4(), uuid.uuid4()
ADMIN = Actor(uuid.uuid4(), frozenset({"admin"}))
OLD = PriceAmounts(100, 200, None, None, None, None)
NEW = PriceAmounts(150, 300, None, None, None, None)
HIGHER = PriceAmounts(900, 900, None, None, None, None)


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    """Sahte modeller ve gerçek bir OpenAI modeli."""
    engine = create_engine(empty_database_url)
    model = {
        "id": MODEL_ID,
        "code": "luna",
        "display_name": "Luna",
        "provider": "openai",
        "gateway": "litellm",
        "gateway_model_name": "openai/gpt-6-luna",
        "kind": "text",
        "capabilities": [],
        "context_window": 1000,
        "max_output_tokens": 100,
        "status": "active",
    }
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
        await connection.run_sync(seed)
        await connection.execute(insert(models).values(model))
        await connection.execute(
            insert(model_prices).values(
                id=FIRST_PRICE,
                model_id=MODEL_ID,
                valid_from=datetime(2026, 12, 1, tzinfo=UTC),
                created_by=ADMIN.user_id,
                **dataclasses.asdict(OLD),
            )
        )
    yield engine
    await engine.dispose()


@pytest.fixture
def changes(engine: AsyncEngine) -> SqlPriceChanges:
    return SqlPriceChanges(engine)


async def _one(changes: SqlPriceChanges) -> WatchedPrice:
    """Sahte modeller listeye girmez, gelen tek model gerçek olandır."""
    (watched,) = await changes.watched()
    return watched


async def _rows(engine: AsyncEngine) -> list[Any]:
    async with engine.connect() as connection:
        query = select(price_changes).order_by(price_changes.c.id)
        return list((await connection.execute(query)).all())


async def _start_all(engine: AsyncEngine) -> None:
    """İleri tarihli fiyatlar başlamış olsun. Sıraları değişmez."""
    async with engine.begin() as connection:
        await connection.execute(
            update(model_prices)
            .where(model_prices.c.valid_from > func.now())
            .values(valid_from=model_prices.c.valid_from - timedelta(minutes=2))
        )


async def test_listeyle_ayni_gorulen_fiyat_isaretlenir(changes: SqlPriceChanges) -> None:
    before = await _one(changes)
    assert await changes.mark_same(before)

    after = await _one(changes)
    assert (before.was_same, after.was_same) == (False, True)
    assert after.current.amounts == after.confirmed == OLD


async def test_son_kontrol_tek_satirda_durur(changes: SqlPriceChanges, engine: AsyncEngine) -> None:
    await changes.mark_checked([])
    await changes.mark_checked([MODEL_ID])
    async with engine.connect() as connection:
        (row,) = (await connection.execute(select(price_checks))).all()
    assert row.unlisted_model_ids == [MODEL_ID]


async def test_yeni_fiyat_kaydi_ve_denetimiyle_yazilir(
    changes: SqlPriceChanges, engine: AsyncEngine
) -> None:
    await changes.mark_same(await _one(changes))
    assert await changes.apply(await _one(changes), NEW, None, is_confirmed=False)

    waiting = await _one(changes)
    assert waiting.upcoming is not None
    assert (waiting.current.amounts, waiting.upcoming.amounts) == (OLD, NEW)
    assert waiting.upcoming.created_by == SYSTEM_USER_ID
    (row,) = await _rows(engine)
    assert (row.status, row.old_price_id, row.new_price_id) == (
        "applied",
        FIRST_PRICE,
        waiting.upcoming.id,
    )
    assert (row.old_amounts, row.new_amounts) == (dataclasses.asdict(OLD), dataclasses.asdict(NEW))
    assert (row.decided_by, row.seen_at) == (None, None)
    async with engine.connect() as connection:
        (log,) = (await connection.execute(select(audit_logs))).all()
    assert (log.actor_type, log.action, log.target_id) == (
        "system",
        "model.price_created",
        str(MODEL_ID),
    )


@pytest.mark.parametrize(("is_confirmed", "expected"), [(False, OLD), (True, NEW)])
async def test_dogrulanmamis_fiyat_olcu_alinmaz(
    changes: SqlPriceChanges, engine: AsyncEngine, is_confirmed: bool, expected: PriceAmounts
) -> None:
    await changes.apply(await _one(changes), NEW, None, is_confirmed=is_confirmed)
    await _start_all(engine)

    after = await _one(changes)
    assert (after.current.amounts, after.was_same, after.confirmed) == (NEW, True, expected)


async def test_bekleyen_degisiklik_tek_satirda_ilerler(
    changes: SqlPriceChanges, engine: AsyncEngine
) -> None:
    await changes.hold(await _one(changes), HIGHER, None, "waiting")
    (first,) = await _rows(engine)
    async with engine.begin() as connection:
        await connection.execute(
            update(price_changes).values(seen_at=func.now(), seen_by=ADMIN.user_id)
        )

    # Yalnızca ikinci kaynağın tutarı değişti: "Gördüm" işareti kalır.
    await changes.hold(await _one(changes), HIGHER, NEW, "waiting")
    (same,) = await _rows(engine)
    assert (same.version, same.seen_by) == (1, ADMIN.user_id)
    assert same.second_amounts == dataclasses.asdict(NEW)

    await changes.hold(await _one(changes), HIGHER, NEW, "asking")
    (asking,) = await _rows(engine)
    assert (asking.id, asking.status, asking.version) == (first.id, "asking", 2)
    assert (asking.seen_at, asking.first_seen_at) == (None, first.first_seen_at)
    assert (await _one(changes)).open_since == first.first_seen_at

    await changes.apply(await _one(changes), HIGHER, HIGHER, is_confirmed=True)
    (applied,) = await _rows(engine)
    assert (applied.id, applied.status, applied.is_confirmed) == (first.id, "applied", True)


async def test_liste_eski_fiyata_donunce_degisiklik_kapanir(
    changes: SqlPriceChanges, engine: AsyncEngine
) -> None:
    await changes.hold(await _one(changes), HIGHER, None, "waiting")
    await changes.mark_same(await _one(changes))

    (row,) = await _rows(engine)
    assert (row.status, row.decided_at is None) == ("withdrawn", False)
    assert (await _one(changes)).open_since is None


async def test_reddedilen_fiyat_yalnizca_eski_fiyat_gecerliyken_hatirlanir(
    changes: SqlPriceChanges, engine: AsyncEngine
) -> None:
    await changes.hold(await _one(changes), HIGHER, None, "asking")
    async with engine.begin() as connection:
        await connection.execute(
            update(price_changes).values(
                status="rejected", decided_at=func.now(), decided_by=ADMIN.user_id
            )
        )
    assert (await _one(changes)).rejected == HIGHER

    await changes.apply(await _one(changes), NEW, None, is_confirmed=False)
    await _start_all(engine)
    assert (await _one(changes)).rejected is None


async def test_yonetici_ayni_anda_fiyat_girdiyse_listeninki_yazilmaz(
    changes: SqlPriceChanges, engine: AsyncEngine
) -> None:
    read = await _one(changes)
    start = datetime.now(UTC) + timedelta(hours=1)
    await SqlManagedPrices(engine).add(ADMIN, MODEL_ID, HIGHER, start)

    assert not await changes.apply(read, NEW, None, is_confirmed=False)
    assert not await changes.hold(read, NEW, None, "asking")
    assert not await changes.mark_same(read)
    assert await _rows(engine) == []


async def test_ayni_anda_iki_yazimdan_biri_gecer(
    changes: SqlPriceChanges, engine: AsyncEngine
) -> None:
    read = await _one(changes)

    done = await asyncio.gather(
        *(changes.apply(read, NEW, None, is_confirmed=False) for _ in range(2))
    )

    assert sorted(done) == [False, True]
    assert len(await _rows(engine)) == 1
