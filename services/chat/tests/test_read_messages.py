"""Mesajların sayfa sayfa ve tek tek okunması, gerçek PostgreSQL'den."""

import uuid

import pytest
from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.answers import SqlAnswerRepository
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.messages import SqlMessageReader
from chat_service.adapters.tables import conversations
from chat_service.application.read_messages import MessageNotFoundError, MessagePage, ReadMessages
from chat_service.domain.completion import AnswerDone, AnswerFailed
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ConversationNotFoundError,
    ModelPreference,
    NewConversation,
    NewTurn,
    NewVersion,
    RequestKey,
    Selection,
)
from chat_service.domain.owner import Member

pytestmark = pytest.mark.anyio
WORKSPACE, CONVERSATION, MODEL = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
OWNER = Member(WORKSPACE, uuid.uuid4())
DONE = AnswerDone(MODEL, None, "stop", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1")
FAILED = AnswerFailed.without_usage(MODEL, "connection_lost")


class Chat:
    """Testin sohbeti. Sıraları sırayla ekler."""

    def __init__(self, engine: AsyncEngine, cipher: DataKeyCipher) -> None:
        self._engine = engine
        self._conversations = SqlConversationRepository(engine, cipher)
        self._answers = SqlAnswerRepository(engine, cipher)
        self.read = ReadMessages(SqlMessageReader(engine, cipher))

    async def ask(self, seq: int, result: AnswerDone | AnswerFailed | None = DONE) -> uuid.UUID:
        """Soruyu yazar, cevabını verilen sonuçla kapatır. Sonuç None ise cevap açık kalır."""
        selection = Selection("auto", None, MODEL, None, None, "none")
        question = (TextPart(f"Soru {seq}"),)
        turn = NewTurn(seq, uuid.uuid4(), question, uuid.uuid4(), selection)
        key = RequestKey(uuid.uuid4(), "hash")
        if seq == 1:
            preference = ModelPreference("auto", None)
            new = NewConversation(
                CONVERSATION, Member(WORKSPACE, uuid.uuid4()), "Başlık", preference
            )
            await self._conversations.start(new, turn, key)
        else:
            await self._conversations.add_turn(
                OWNER, CONVERSATION, turn, key, after=await self._latest()
            )
        await self._finish(turn.answer_id, result, f"Cevap {seq}")
        return turn.answer_id

    async def regenerate(
        self, seq: int, variant: int, result: AnswerDone | AnswerFailed | None
    ) -> None:
        """Son sıraya yeni bir sürüm ekler ve verilen sonuçla kapatır."""
        selection = Selection("auto", None, MODEL, None, None, "none")
        version = NewVersion(seq, variant, uuid.uuid4(), selection)
        key = RequestKey(uuid.uuid4(), "hash")
        await self._conversations.add_version(
            OWNER, CONVERSATION, version, key, after=await self._latest()
        )
        await self._finish(version.answer_id, result, f"Cevap {seq}, sürüm {variant}")

    async def _latest(self) -> uuid.UUID:
        return (await self._conversations.load(OWNER, CONVERSATION)).latest_answer_id

    async def _finish(
        self, answer_id: uuid.UUID, result: AnswerDone | AnswerFailed | None, text: str
    ) -> None:
        if isinstance(result, AnswerDone):
            await self._answers.complete(answer_id, result, text)
        elif result is not None:
            await self._answers.fail(answer_id, result)

    async def page(self, before_seq: int | None = None, limit: int = 20) -> MessagePage:
        return await self.read.page(OWNER, CONVERSATION, before_seq=before_seq, limit=limit)


@pytest.fixture
def chat(engine: AsyncEngine, cipher: DataKeyCipher) -> Chat:
    return Chat(engine, cipher)


def _texts(page: MessagePage) -> list[str]:
    return ["".join(part.text for part in message.content) for message in page.items]


async def test_mesajlar_yeniden_eskiye_sayfa_sayfa_gelir(chat: Chat) -> None:
    for seq in (1, 2, 3):
        await chat.ask(seq)

    first = await chat.page(limit=2)
    second = await chat.page(before_seq=first.next_before_seq, limit=2)

    assert _texts(first) == ["Cevap 3", "Soru 3", "Cevap 2", "Soru 2"]
    assert _texts(second) == ["Cevap 1", "Soru 1"]
    assert (first.next_before_seq, second.next_before_seq) == (2, None)


@pytest.mark.parametrize(
    ("second", "shown"),
    [(DONE, 2), (FAILED, 1), (None, 2)],
    ids=["basarili-yeni-surum", "hatali-yeni-surum", "akan-yeni-surum"],
)
async def test_siranin_tek_surumu_gosterilir(
    chat: Chat, second: AnswerDone | AnswerFailed | None, shown: int
) -> None:
    await chat.ask(1)
    await chat.regenerate(1, 2, second)

    answer, question = (await chat.page()).items

    assert (answer.variant, answer.variant_count) == (shown, 2)
    assert question.role == "user"


async def test_basarili_surum_yoksa_en_yeni_hata_gosterilir(chat: Chat) -> None:
    await chat.ask(1, FAILED)
    await chat.regenerate(1, 2, FAILED)

    answer = (await chat.page()).items[0]

    assert (answer.variant, answer.status, answer.error_code) == (2, "failed", "connection_lost")


async def test_bir_siranin_butun_surumleri_istenebilir(chat: Chat) -> None:
    await chat.ask(1)
    await chat.regenerate(1, 2, FAILED)
    await chat.ask(2)

    page = await chat.read.versions(OWNER, CONVERSATION, 1)

    assert [(m.role, m.variant) for m in page.items] == [
        ("assistant", 2),
        ("assistant", 1),
        ("user", 1),
    ]
    assert (await chat.read.versions(OWNER, CONVERSATION, 9)).items == []


async def test_tek_mesaj_okunur(chat: Chat) -> None:
    answer_id = await chat.ask(1)

    message = await chat.read.one(OWNER, answer_id)

    assert message.content == (TextPart("Cevap 1"),)
    assert (message.status, message.finish_reason, message.model_id) == ("completed", "stop", MODEL)
    assert message.completed_at is not None


async def test_baska_alanin_ve_silinmis_sohbetin_mesaji_bulunamaz(
    chat: Chat, engine: AsyncEngine
) -> None:
    answer_id = await chat.ask(1)

    async def assert_not_found(owner: Member) -> None:
        with pytest.raises(MessageNotFoundError):
            await chat.read.one(owner, answer_id)
        with pytest.raises(ConversationNotFoundError):
            await chat.read.page(owner, CONVERSATION, before_seq=None, limit=20)

    await assert_not_found(Member(uuid.uuid4(), uuid.uuid4()))
    async with engine.begin() as connection:
        await connection.execute(
            update(conversations).values(deleted_at=func.now(), purge_after=func.now())
        )
    await assert_not_found(OWNER)
