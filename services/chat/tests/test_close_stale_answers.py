"""Bekçi görev: üreticisi çökmüş cevabın gerçek PostgreSQL'de kapatılması."""

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.answers import SqlAnswerRepository, SqlOpenAnswers
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.tables import messages, outbox
from chat_service.application.close_stale_answers import CloseStaleAnswers
from chat_service.domain.completion import AnswerDone, AnswerFailed
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    RequestKey,
    Selection,
)
from chat_service.domain.owner import Member

pytestmark = pytest.mark.anyio
MODEL = uuid.uuid4()
DONE = AnswerDone(MODEL, None, "stop", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1")


class Chats:
    def __init__(self, engine: AsyncEngine, cipher: DataKeyCipher) -> None:
        self._engine = engine
        self._conversations = SqlConversationRepository(engine, cipher)
        self.answers = SqlAnswerRepository(engine, cipher)

    async def open_answer(self, age: timedelta, *, streaming: bool = False) -> uuid.UUID:
        """Verilen süre önce başlamış ve hâlâ açık bir cevap. Her biri kendi sohbetinde."""
        answer_id = uuid.uuid4()
        selection = Selection("auto", None, MODEL, None, None, "none")
        auto = ModelPreference("auto", None)
        await self._conversations.start(
            NewConversation(uuid.uuid4(), Member(uuid.uuid4(), uuid.uuid4()), "Başlık", auto),
            NewTurn(1, uuid.uuid4(), (TextPart("Soru"),), answer_id, selection),
            RequestKey(uuid.uuid4(), "hash"),
        )
        if streaming:
            await self.answers.start_streaming(answer_id)
        async with self._engine.begin() as connection:
            await connection.execute(
                update(messages)
                .where(messages.c.id == answer_id)
                .values(created_at=func.now() - age)
            )
        return answer_id

    async def status(self, answer_id: uuid.UUID) -> tuple[str, str | None]:
        query = select(messages.c.status, messages.c.error_code).where(messages.c.id == answer_id)
        async with self._engine.connect() as connection:
            row = (await connection.execute(query)).one()
        return row.status, row.error_code

    async def events(self) -> list[tuple[str, str]]:
        async with self._engine.connect() as connection:
            rows = (await connection.execute(select(outbox))).all()
        return [(row.event_type, row.payload["message_id"]) for row in rows]


@pytest.fixture
def chats(engine: AsyncEngine, cipher: DataKeyCipher) -> Chats:
    return Chats(engine, cipher)


@pytest.mark.parametrize("streaming", [False, True])
async def test_suresi_gecen_acik_cevap_kapatilir(
    engine: AsyncEngine, chats: Chats, streaming: bool
) -> None:
    stale = await chats.open_answer(timedelta(minutes=7, seconds=5), streaming=streaming)
    running = await chats.open_answer(timedelta(minutes=6, seconds=55), streaming=streaming)

    assert await CloseStaleAnswers(SqlOpenAnswers(engine))() == 1

    assert await chats.status(stale) == ("failed", "interrupted")
    assert (await chats.status(running))[0] in ("pending", "streaming")
    assert await chats.events() == [("message.failed", str(stale))]


async def test_biten_eski_cevaba_dokunulmaz(engine: AsyncEngine, chats: Chats) -> None:
    answer_id = await chats.open_answer(timedelta(hours=1))
    await chats.answers.complete(answer_id, DONE, "Merhaba")

    assert await CloseStaleAnswers(SqlOpenAnswers(engine))() == 0

    assert await chats.status(answer_id) == ("completed", None)


async def test_uretici_ve_iki_bekci_yarisirsa_yalnizca_biri_kazanir(
    engine: AsyncEngine, chats: Chats
) -> None:
    for _ in range(10):
        answer_id = await chats.open_answer(timedelta(minutes=8))
        watchdog = CloseStaleAnswers(SqlOpenAnswers(engine))

        produced, *closed = await asyncio.gather(
            chats.answers.complete(answer_id, DONE, "Merhaba"), watchdog(), watchdog()
        )

        assert int(produced) + sum(closed) == 1
        expected = ("completed", None) if produced else ("failed", "interrupted")
        assert await chats.status(answer_id) == expected
        assert [id_ for _, id_ in await chats.events()].count(str(answer_id)) == 1


async def test_kapatilamayan_cevap_digerlerini_bekletmez(engine: AsyncEngine, chats: Chats) -> None:
    broken = await chats.open_answer(timedelta(minutes=9))
    other = await chats.open_answer(timedelta(minutes=8))

    class OneBroken(SqlOpenAnswers):
        async def fail(self, answer_id: uuid.UUID, result: AnswerFailed) -> bool:
            if answer_id == broken:
                raise RuntimeError("bozuk satır")
            return await super().fail(answer_id, result)

    assert await CloseStaleAnswers(OneBroken(engine))() == 1
    assert await chats.status(other) == ("failed", "interrupted")
