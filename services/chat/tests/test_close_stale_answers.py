"""Bekçi görev: üreticisi çökmüş cevabın gerçek PostgreSQL'de kapatılması."""

import asyncio
import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.answers import SqlAnswerRepository, SqlOpenAnswers
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.tables import messages, outbox
from chat_service.application.close_stale_answers import CloseStaleAnswers
from chat_service.domain.completion import AnswerDone, AnswerFailed, AnswerSpending
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    RequestKey,
    Selection,
)
from chat_service.domain.owner import Member
from chat_service.ports.model_service import SpendingUnavailableError

pytestmark = pytest.mark.anyio
MODEL = uuid.uuid4()
DONE = AnswerDone(MODEL, None, "stop", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1")


SPENT = AnswerSpending(
    False, MODEL, None, 12, 7, 300, 1500, 2, 5, ("counted_text",), True, 840, "v1", "low"
)


class FakeSpendings:
    """model'in harcama kaydı. Hata verilirse onu fırlatır, hangs ise hiç cevap vermez."""

    def __init__(
        self, answer: AnswerSpending | Exception | None = None, *, hangs: bool = False
    ) -> None:
        self._answer = answer
        self._hangs = hangs
        self.asked: list[uuid.UUID] = []

    async def spending(self, answer_id: uuid.UUID) -> AnswerSpending | None:
        self.asked.append(answer_id)
        if self._hangs:
            await asyncio.Event().wait()
        if isinstance(self._answer, Exception):
            raise self._answer
        return self._answer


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

    async def payload(self) -> dict[str, Any]:
        """Yazılan tek olayın içeriği."""
        async with self._engine.connect() as connection:
            payload: dict[str, Any] = (
                await connection.execute(select(outbox.c.payload))
            ).scalar_one()
        return payload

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

    assert await CloseStaleAnswers(SqlOpenAnswers(engine), FakeSpendings())() == 1

    assert await chats.status(stale) == ("failed", "interrupted")
    assert (await chats.status(running))[0] in ("pending", "streaming")
    assert await chats.events() == [("message.failed", str(stale))]


async def test_biten_eski_cevaba_dokunulmaz(engine: AsyncEngine, chats: Chats) -> None:
    answer_id = await chats.open_answer(timedelta(hours=1))
    await chats.answers.complete(answer_id, DONE, "Merhaba")

    assert await CloseStaleAnswers(SqlOpenAnswers(engine), FakeSpendings())() == 0

    assert await chats.status(answer_id) == ("completed", None)


async def test_uretici_ve_iki_bekci_yarisirsa_yalnizca_biri_kazanir(
    engine: AsyncEngine, chats: Chats
) -> None:
    for _ in range(10):
        answer_id = await chats.open_answer(timedelta(minutes=8))
        watchdog = CloseStaleAnswers(SqlOpenAnswers(engine), FakeSpendings())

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

    assert await CloseStaleAnswers(OneBroken(engine), FakeSpendings())() == 1
    assert await chats.status(other) == ("failed", "interrupted")


async def test_kapatilan_cevabin_harcamasi_modelden_ogrenilir(
    engine: AsyncEngine, chats: Chats
) -> None:
    answer_id = await chats.open_answer(timedelta(minutes=8))
    spendings = FakeSpendings(SPENT)

    assert await CloseStaleAnswers(SqlOpenAnswers(engine), spendings)() == 1

    assert spendings.asked == [answer_id]
    payload = await chats.payload()
    assert (payload["error_code"], payload["cost"], payload["platform_cost"]) == (
        "interrupted",
        2,
        5,
    )
    assert (payload["input_tokens"], payload["output_tokens"]) == (12, 7)
    assert (payload["cost_notes"], payload["latency_ms"]) == (["counted_text"], 840)


@pytest.mark.parametrize(
    "spendings",
    [
        FakeSpendings(None),
        FakeSpendings(SpendingUnavailableError("503")),
        FakeSpendings(RuntimeError("kod hatası")),
        FakeSpendings(hangs=True),
    ],
    ids=["kayit-yok", "ulasilamiyor", "beklenmeyen-hata", "cevap-vermiyor"],
)
async def test_harcama_ogrenilemese_de_cevap_kapatilir(
    engine: AsyncEngine, chats: Chats, spendings: FakeSpendings
) -> None:
    answer_id = await chats.open_answer(timedelta(minutes=8))

    async with asyncio.timeout(5):
        assert await CloseStaleAnswers(SqlOpenAnswers(engine), spendings, ask_seconds=0.05)() == 1

    assert await chats.status(answer_id) == ("failed", "interrupted")
    payload = await chats.payload()
    assert (payload["cost"], payload["cost_notes"]) == (0, ["cost_unknown"])
    # Bir kez sorar, tekrar denemek turu uzatırdı.
    assert spendings.asked == [answer_id]
