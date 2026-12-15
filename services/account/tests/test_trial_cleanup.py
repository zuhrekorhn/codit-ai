"""Deneme oturumlarının silinmesi: süresi dolunca ve hesap silinince."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from codit_platform.cleanup import clean_up
from codit_platform.db import create_engine
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from account_service.adapters.cleanup import cleanup_steps
from account_service.adapters.deletions import SqlAccountDeletions
from account_service.adapters.tables import metadata, trial_messages, trial_sessions, users

pytestmark = pytest.mark.anyio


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


async def _add_session(
    engine: AsyncEngine, *, age: timedelta = timedelta(), user_id: uuid.UUID | None = None
) -> uuid.UUID:
    """Bir mesajı ve o mesajın bir yeniden denemesi olan oturum."""
    session_id, message_id, now = uuid.uuid4(), uuid.uuid4(), datetime.now(UTC)
    session = {"id": session_id, "ip_hash": "ip", "device_hash": "cihaz", "user_id": user_id}
    times = {"created_at": now - age, "claimed_at": now if user_id else None}
    async with engine.begin() as connection:
        await connection.execute(insert(trial_sessions).values(**session, **times))
        for key, retry_of in ((message_id, None), (uuid.uuid4(), message_id)):
            await connection.execute(
                insert(trial_messages).values(
                    message_id=key, trial_session_id=session_id, retry_of=retry_of
                )
            )
    return session_id


async def _left(engine: AsyncEngine) -> tuple[set[uuid.UUID], set[uuid.UUID]]:
    async with engine.connect() as connection:
        sessions = (await connection.execute(select(trial_sessions.c.id))).scalars().all()
        owners = (
            (await connection.execute(select(trial_messages.c.trial_session_id))).scalars().all()
        )
    return set(sessions), set(owners)


async def _add_user(engine: AsyncEngine) -> uuid.UUID:
    user_id = uuid.uuid4()
    async with engine.begin() as connection:
        row = {"id": user_id, "keycloak_sub": str(user_id), "display_name": "Ayşe"}
        await connection.execute(insert(users).values(**row))
    return user_id


async def test_yedi_gunu_dolan_oturum_mesajlariyla_silinir(engine: AsyncEngine) -> None:
    ayse = await _add_user(engine)
    await _add_session(engine, age=timedelta(days=7, minutes=1))
    await _add_session(engine, age=timedelta(days=7, minutes=1), user_id=ayse)
    recent = await _add_session(engine, age=timedelta(days=6, hours=23))

    await clean_up(cleanup_steps(engine), asyncio.Event())

    assert await _left(engine) == ({recent}, {recent})


async def test_hesap_silinince_kisinin_denemesi_hemen_silinir(engine: AsyncEngine) -> None:
    ayse, mehmet = await _add_user(engine), await _add_user(engine)
    await _add_session(engine, user_id=ayse)
    kept = await _add_session(engine, user_id=mehmet)

    await SqlAccountDeletions(engine).delete(ayse)

    assert await _left(engine) == ({kept}, {kept})
