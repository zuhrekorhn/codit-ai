"""Az yetkili veritabanı kullanıcısıyla model'in gerçek kodunu çalıştırır (ADR 0008)."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from codit_platform.audit import write_audit_log
from codit_platform.db import create_engine
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.moderation_blocks import SqlModerationBlocks
from model_service.adapters.tables import audit_logs, models, moderation_blocks, outbox
from model_service.domain.moderation_decision import ModerationDecision
from model_service.record_script_requests import ScriptRequest, record
from model_service.seed import FAKE_MODEL_ID, seed

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(migrate_for_app: Callable[[str], str]) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(await asyncio.to_thread(migrate_for_app, "model"))
    yield engine
    await engine.dispose()


async def test_engellenen_istek_kaydedilir(engine: AsyncEngine) -> None:
    """Kod kayıt hatasını yutuyor. Sıra sayacının yetkisi eksik olsa satır sessizce kaybolurdu."""
    blocked = ModerationDecision(
        is_allowed=False,
        topic="hate",
        level="low",
        score=0.5,
        threshold=0.48,
        checked_topics=("hate",),
        provider_version="omni-moderation-latest",
    )

    await SqlModerationBlocks(engine).write("text", blocked)

    async with engine.connect() as connection:
        assert await connection.scalar(select(func.count()).select_from(moderation_blocks)) == 1


async def test_baslangic_verisi_ve_olcum_istekleri_yazilir(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.run_sync(seed)
        code = await connection.scalar(select(models.c.code).where(models.c.id == FAKE_MODEL_ID))
    request = ScriptRequest.model_validate(
        {
            "id": uuid.uuid4(),
            "run_name": "Uzun sohbet",
            "model": code,
            "asked_at": datetime(2026, 12, 22, 9, 30, tzinfo=UTC),
            "reasoning_effort": "low",
            "latency_ms": 900,
            "usage": {"input_tokens": 1_000, "output_tokens": 100, "reasoning_tokens": 60},
        }
    )

    await record(engine, [request])

    async with engine.connect() as connection:
        assert await connection.scalar(select(func.count()).select_from(outbox)) == 1


async def test_denetim_kaydi_yazilir(engine: AsyncEngine) -> None:
    async with AsyncSession(engine) as session, session.begin():
        await write_audit_log(
            session,
            audit_logs,
            actor_user_id=None,
            actor_roles=(),
            action="model.updated",
            target_type="model",
            target_id="1",
            after={"display_name": "Yeni"},
        )

    async with engine.connect() as connection:
        rows = (await connection.execute(select(audit_logs))).all()
    assert [(row.action, row.after) for row in rows] == [
        ("model.updated", {"display_name": "Yeni"})
    ]
