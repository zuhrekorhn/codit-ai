"""Hesap silinince sohbetlerin silinmesi, gerçek PostgreSQL'de."""

import asyncio
import json
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from codit_platform.cleanup import clean_up
from codit_platform.consumer import Outcome, process_event
from sqlalchemy import Row, Table, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.answers import SqlAnswerRepository
from chat_service.adapters.cleanup import cleanup_steps
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.message_ratings import SqlMessageRatings
from chat_service.adapters.message_reports import SqlMessageReports
from chat_service.adapters.saved_conversations import SqlSavedConversations
from chat_service.adapters.tables import (
    conversations,
    deleted_accounts,
    idempotency_keys,
    message_contents,
    message_ratings,
    message_reports,
    messages,
    processed_events,
)
from chat_service.domain.completion import AnswerDone
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    RequestKey,
    Selection,
)
from chat_service.domain.owner import Member
from chat_service.domain.report import Report
from chat_service.worker import HANDLERS

pytestmark = pytest.mark.anyio
EXAMPLE = (
    Path(__file__).resolve().parents[3] / "contracts/events/examples/user.deleted.v1/valid.json"
)
MODEL = uuid.uuid4()
DONE = AnswerDone(MODEL, None, "stop", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1")
MINUTE = timedelta(minutes=1)


class Person:
    """Bir kullanıcı, kişisel alanı ve oradaki sohbetleri."""

    def __init__(self, engine: AsyncEngine, cipher: DataKeyCipher) -> None:
        self.user_id, self.workspace_id = uuid.uuid4(), uuid.uuid4()
        self._engine = engine
        self._conversations = SqlConversationRepository(engine, cipher)
        self._saved = SqlSavedConversations(engine, cipher)
        self._answers = SqlAnswerRepository(engine, cipher)
        self._ratings = SqlMessageRatings(engine)
        self._reports = SqlMessageReports(engine, cipher)

    async def chat(self, *, answered: bool = True) -> tuple[uuid.UUID, uuid.UUID]:
        """Tek sorulu bir sohbet açar, sohbetin ve cevabın kimliğini döner."""
        conversation_id, answer_id = uuid.uuid4(), uuid.uuid4()
        await self._conversations.start(
            NewConversation(
                conversation_id,
                self._owner,
                "Başlık",
                ModelPreference("auto", None),
            ),
            NewTurn(
                1,
                uuid.uuid4(),
                (TextPart("Soru"),),
                answer_id,
                Selection("auto", None, MODEL, None, None, "none"),
            ),
            RequestKey(uuid.uuid4(), "hash"),
        )
        if answered:
            await self._answers.complete(answer_id, DONE, "Cevap")
        return conversation_id, answer_id

    @property
    def _owner(self) -> Member:
        return Member(self.workspace_id, self.user_id)

    async def like(self, answer_id: uuid.UUID) -> None:
        await self._ratings.set(answer_id, "like")

    async def report(self, answer_id: uuid.UUID) -> None:
        await self._reports.add(answer_id, Report("harmful", "Not"))

    async def delete_chat(self, conversation_id: uuid.UUID, keep_for: timedelta) -> None:
        await self._saved.delete(self._owner, conversation_id, keep_for)

    async def visible_chats(self) -> int:
        return len(await self._saved.latest(self._owner, after=None, limit=10))

    async def stopped(self, answer_id: uuid.UUID) -> bool:
        return answer_id in await self._answers.find_cancelled([answer_id])

    async def delete_account(self) -> Outcome:
        event = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        event["event_id"] = str(uuid.uuid4())
        event["payload"] = {
            "user_id": str(self.user_id),
            "workspace_ids": [str(self.workspace_id)],
        }
        return await _process(self._engine, event)


@pytest.fixture
def ayse(engine: AsyncEngine, cipher: DataKeyCipher) -> Person:
    return Person(engine, cipher)


@pytest.fixture
def mehmet(engine: AsyncEngine, cipher: DataKeyCipher) -> Person:
    return Person(engine, cipher)


async def _process(engine: AsyncEngine, event: dict[str, Any]) -> Outcome:
    return await process_event(engine, processed_events, json.dumps(event).encode(), {}, HANDLERS)


async def _rows(engine: AsyncEngine, table: Table) -> list[Row[Any]]:
    async with engine.connect() as connection:
        return list((await connection.execute(select(table))).all())


async def _minutes_left(engine: AsyncEngine, conversation_id: uuid.UUID) -> float:
    """Sohbetin kalıcı silinmesine kaç dakika kaldı?"""
    query = select(conversations.c.purge_after - func.clock_timestamp()).where(
        conversations.c.id == conversation_id
    )
    async with engine.connect() as connection:
        left: timedelta = (await connection.execute(query)).scalar_one()
    return left / MINUTE


async def _pass_time(engine: AsyncEngine, time: timedelta) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            update(conversations).values(
                deleted_at=conversations.c.deleted_at - time,
                purge_after=conversations.c.purge_after - time,
            )
        )


async def _clean(engine: AsyncEngine) -> None:
    async with asyncio.timeout(10):
        await clean_up(cleanup_steps(engine), asyncio.Event())


async def test_sohbetler_hemen_kaybolur_on_dakika_sonra_silinir(
    engine: AsyncEngine, ayse: Person
) -> None:
    _, answer_id = await ayse.chat()
    await ayse.like(answer_id)
    await ayse.report(answer_id)

    assert await ayse.delete_account() is Outcome.ACK

    assert await ayse.visible_chats() == 0
    await _clean(engine)
    assert len(await _rows(engine, conversations)) == 1
    assert len(await _rows(engine, message_ratings)) == 1
    assert len(await _rows(engine, message_reports)) == 1
    await _pass_time(engine, 10 * MINUTE)
    await _clean(engine)
    tables = (
        conversations,
        messages,
        message_contents,
        message_ratings,
        message_reports,
        idempotency_keys,
    )
    for table in tables:
        assert await _rows(engine, table) == []
    (account,) = await _rows(engine, deleted_accounts)
    assert (account.workspace_id, account.user_id) == (ayse.workspace_id, ayse.user_id)


async def test_baska_hesabin_sohbetine_dokunulmaz(ayse: Person, mehmet: Person) -> None:
    _, answer_id = await mehmet.chat(answered=False)

    await ayse.delete_account()

    assert await mehmet.visible_chats() == 1
    assert not await mehmet.stopped(answer_id)


async def test_daha_once_silinen_sohbet_otuz_gunu_beklemez(
    engine: AsyncEngine, ayse: Person
) -> None:
    (waiting, _), (almost_gone, _) = await ayse.chat(), await ayse.chat()
    await ayse.delete_chat(waiting, timedelta(days=30))
    await ayse.delete_chat(almost_gone, 3 * MINUTE)

    await ayse.delete_account()

    assert 9 < await _minutes_left(engine, waiting) <= 10
    # Zamanı daha yakın olan sohbetin süresi uzatılmaz.
    assert await _minutes_left(engine, almost_gone) <= 3


async def test_akan_cevap_durdurulur(ayse: Person) -> None:
    _, answer_id = await ayse.chat(answered=False)

    await ayse.delete_account()

    assert await ayse.stopped(answer_id)


async def test_ikinci_silme_olayi_sureyi_uzatmaz(engine: AsyncEngine, ayse: Person) -> None:
    await ayse.chat()
    await ayse.delete_account()
    await _pass_time(engine, 5 * MINUTE)
    tables = (conversations, deleted_accounts)
    before = [await _rows(engine, table) for table in tables]

    assert await ayse.delete_account() is Outcome.ACK

    assert [await _rows(engine, table) for table in tables] == before


async def test_silmeden_sonra_acilan_sohbet_de_silinir(
    engine: AsyncEngine, ayse: Person, mehmet: Person
) -> None:
    await ayse.delete_account()
    late, answer_id = await ayse.chat(answered=False)
    await mehmet.chat()

    await _clean(engine)

    assert await ayse.visible_chats() == 0
    assert 9 < await _minutes_left(engine, late) <= 10
    assert await ayse.stopped(answer_id)
    assert await mehmet.visible_chats() == 1


async def test_temizlik_doksan_gunden_once_silinen_hesaba_bakmaz(
    engine: AsyncEngine, ayse: Person
) -> None:
    await ayse.delete_account()
    async with engine.begin() as connection:
        await connection.execute(
            update(deleted_accounts).values(deleted_at=func.now() - timedelta(days=91))
        )
    await ayse.chat()

    await _clean(engine)

    assert await ayse.visible_chats() == 1


async def test_silinmis_hesap_kaydi_uc_yil_sonra_silinir(engine: AsyncEngine) -> None:
    old, recent = uuid.uuid4(), uuid.uuid4()
    async with engine.begin() as connection:
        for workspace_id, days in ((old, 1097), (recent, 1095)):
            await connection.execute(
                insert(deleted_accounts).values(
                    workspace_id=workspace_id,
                    user_id=uuid.uuid4(),
                    deleted_at=func.now() - timedelta(days=days),
                )
            )

    await _clean(engine)

    assert [row.workspace_id for row in await _rows(engine, deleted_accounts)] == [recent]


async def test_bozuk_silme_olayi_dlqya_gider(engine: AsyncEngine) -> None:
    event = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    event["payload"]["workspace_ids"] = ["kimlik değil"]

    assert await _process(engine, event) is Outcome.DEAD_LETTER

    assert await _rows(engine, deleted_accounts) == []
