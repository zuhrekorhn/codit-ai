"""Sohbetin ve mesajların gerçek PostgreSQL'de şifreli kaydedilmesi."""

import asyncio
import base64
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from codit_platform.db import create_engine
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.env_master_key import EnvMasterKey
from chat_service.adapters.tables import conversations, message_contents, messages, metadata
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    RecordedRequest,
    RequestAlreadyRecordedError,
    RequestKey,
    Selection,
)

pytestmark = pytest.mark.anyio
WORKSPACE = uuid.uuid4()
USER = uuid.uuid4()
MODEL = uuid.uuid4()
AUTO = ModelPreference("auto", None)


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


@pytest.fixture
async def repository(engine: AsyncEngine) -> SqlConversationRepository:
    setting = SecretStr("mk1=" + base64.b64encode(b"a" * 32).decode())
    cipher = DataKeyCipher(engine, EnvMasterKey(setting))
    await cipher.load()
    return SqlConversationRepository(engine, cipher)


def _conversation(preference: ModelPreference = AUTO) -> NewConversation:
    return NewConversation(uuid.uuid4(), WORKSPACE, USER, "Gizli başlık", preference)


def _turn(seq: int = 1, text: str = "Gizli soru") -> NewTurn:
    selection = Selection("auto", None, MODEL, None, None, "none")
    return NewTurn(seq, uuid.uuid4(), (TextPart(text),), uuid.uuid4(), selection)


def _key(request_hash: str = "hash") -> RequestKey:
    return RequestKey(uuid.uuid4(), request_hash)


async def _count(engine: AsyncEngine) -> tuple[int, int]:
    async with engine.connect() as connection:
        rows = [
            (await connection.execute(select(func.count()).select_from(table))).scalar_one()
            for table in (conversations, messages)
        ]
    return rows[0], rows[1]


async def test_bekleyen_cevap_secimi_tasir(
    engine: AsyncEngine, repository: SqlConversationRepository
) -> None:
    turn = _turn()
    await repository.start(_conversation(), turn, _key())

    async with engine.connect() as connection:
        row = (
            await connection.execute(select(messages).where(messages.c.id == turn.answer_id))
        ).one()
    assert (row.model_id, row.selection_mode, row.classifier_version) == (MODEL, "auto", "none")
    assert row.reservation_id is None


async def test_metin_ve_baslik_veritabaninda_okunamaz(
    engine: AsyncEngine, repository: SqlConversationRepository
) -> None:
    await repository.start(_conversation(), _turn(), _key())

    async with engine.connect() as connection:
        title = (await connection.execute(select(conversations.c.title_encrypted))).scalar_one()
        body = (await connection.execute(select(message_contents.c.body_encrypted))).scalar_one()
    assert b"Gizli" not in title + body


async def test_istek_anahtariyla_bulunur(repository: SqlConversationRepository) -> None:
    turn, key = _turn(), _key()
    assert await repository.find_request(WORKSPACE, key.key) is None

    await repository.start(_conversation(), turn, key)

    recorded = await repository.find_request(WORKSPACE, key.key)
    assert recorded == RecordedRequest("hash", turn.answer_id)
    assert await repository.find_request(uuid.uuid4(), key.key) is None


async def test_ayni_istek_ayni_anda_iki_kez_gelirse_tek_sohbet_acilir(
    engine: AsyncEngine, repository: SqlConversationRepository
) -> None:
    key, turns = _key(), [_turn(), _turn()]

    results = await asyncio.gather(
        *(repository.start(_conversation(), turn, key) for turn in turns), return_exceptions=True
    )

    winner = turns[results.index(None)]
    (error,) = [result for result in results if result is not None]
    assert isinstance(error, RequestAlreadyRecordedError)
    assert error.recorded == RecordedRequest("hash", winner.answer_id)
    assert await _count(engine) == (1, 2)
