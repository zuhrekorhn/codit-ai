"""Denetim ayarlarının gerçek PostgreSQL'den okunup yazılması (adapters/moderation_topics.py)."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import pytest
from codit_platform.db import create_engine as create_async_engine
from sqlalchemy import create_engine

from model_service.adapters.moderation_topics import SqlModerationTopics
from model_service.adapters.tables import metadata
from model_service.domain.managed_model import Actor
from model_service.domain.moderation_topic import TopicNotFoundError
from model_service.seed import SYSTEM_USER_ID, seed

pytestmark = pytest.mark.anyio
ACTOR = Actor(SYSTEM_USER_ID, frozenset({"admin"}))


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def topics(empty_database_url: str) -> AsyncIterator[SqlModerationTopics]:
    """Başlangıç verisi, testin kendi bağlantısıyla yazılıyor."""
    setup = create_engine(empty_database_url)
    metadata.create_all(setup)
    with setup.begin() as connection:
        seed(connection)
    setup.dispose()
    engine = create_async_engine(empty_database_url)
    yield SqlModerationTopics(engine)
    await engine.dispose()


async def test_satiri_olmayan_konu_reddediliyor(topics: SqlModerationTopics) -> None:
    """Uç bu hataya düşmüyor, kanal ve konu adlarını FastAPI doğruluyor.

    Yine de adaptör sessizce bir şey uydurmamalı. Konu listesi büyürse satırı henüz açılmamış
    bir konu bu yola düşebilir, o zaman durması gerekiyor.
    """
    with pytest.raises(TopicNotFoundError):
        await topics.update(ACTOR, "text", "siyaset", is_enabled=False, level=None)


async def test_kademeler_hep_ayni_sirada_geliyor(topics: SqlModerationTopics) -> None:
    """Panelde düşükten yükseğe dizili dursunlar. Veritabanı sırasına güvenmiyorum."""
    found = await topics.all()
    hate = next(topic for topic in found if (topic.channel, topic.topic) == ("text", "hate"))

    assert [level.level for level in hate.levels] == ["low", "medium", "high"]


async def test_degisiklik_satira_yaziliyor(topics: SqlModerationTopics) -> None:
    changed = await topics.update(ACTOR, "text", "hate", is_enabled=False, level="high")

    assert (changed.is_enabled, changed.level) == (False, "high")
    assert changed.updated_by == ACTOR.user_id
