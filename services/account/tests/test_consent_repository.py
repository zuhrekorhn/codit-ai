"""Onay geçmişinin gerçek PostgreSQL'de saklanması."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from typing import Any, get_args

import pytest
from codit_platform.db import create_engine
from sqlalchemy import insert, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from account_service.adapters.consents import SqlConsentRepository
from account_service.adapters.tables import consents, metadata, users
from account_service.domain.consent import ConsentDecision, ConsentType

pytestmark = pytest.mark.anyio
YES = ConsentDecision("marketing", "v1", granted=True)
NO = ConsentDecision("marketing", "v1", granted=False)


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


async def _add_user(engine: AsyncEngine, sub: str) -> uuid.UUID:
    user_id = uuid.uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            insert(users).values(id=user_id, keycloak_sub=sub, display_name="Ayşe")
        )
    return user_id


async def test_her_turun_son_evet_ve_son_hayir_karari_okunur(engine: AsyncEngine) -> None:
    repository = SqlConsentRepository(engine)
    ayse, can = await _add_user(engine, "kc-1"), await _add_user(engine, "kc-2")
    newer = ConsentDecision("marketing", "v2", granted=True)
    for decision in (YES, NO, newer):
        await repository.add(ayse, (decision,))
    await repository.add(can, (ConsentDecision("terms", "v1", granted=True),))

    records = sorted(await repository.latest(ayse), key=lambda r: r.decided_at)

    assert [record.decision for record in records] == [NO, newer]
    assert records[0].decided_at.tzinfo is not None


async def test_eski_satirlar_kalir(engine: AsyncEngine) -> None:
    ayse = await _add_user(engine, "kc-1")
    for decision in (YES, NO, YES):
        await SqlConsentRepository(engine).add(ayse, (decision,))

    async with engine.connect() as connection:
        rows = await connection.execute(select(consents.c.granted).order_by(consents.c.created_at))
        assert list(rows.scalars()) == [True, False, True]


async def test_biri_yazilamazsa_hicbiri_kaydedilmez(engine: AsyncEngine) -> None:
    ayse = await _add_user(engine, "kc-1")
    unknown = ConsentDecision("cookies", "v1", granted=True)  # type: ignore[arg-type]

    with pytest.raises(DBAPIError):
        await SqlConsentRepository(engine).add(ayse, (YES, unknown))

    assert await SqlConsentRepository(engine).latest(ayse) == ()


async def test_kodun_bildigi_her_tur_kaydedilebilir(engine: AsyncEngine) -> None:
    ayse = await _add_user(engine, "kc-1")
    decisions = tuple(ConsentDecision(kind, "v1", True) for kind in get_args(ConsentType))

    await SqlConsentRepository(engine).add(ayse, decisions)

    assert len(await SqlConsentRepository(engine).latest(ayse)) == 5
