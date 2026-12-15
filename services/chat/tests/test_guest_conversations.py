"""Misafirin sohbeti: kim görebilir ve cevabı hangi olayla bildirilir?"""

import json
import uuid
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.answers import SqlAnswerRepository
from chat_service.adapters.conversation_claims import SqlConversationClaims
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.messages import SqlMessageReader
from chat_service.adapters.saved_conversations import SqlSavedConversations
from chat_service.adapters.tables import outbox
from chat_service.domain.completion import AnswerDone
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ConversationNotFoundError,
    ModelPreference,
    NewConversation,
    NewTurn,
    RequestKey,
    Selection,
)
from chat_service.domain.owner import Guest, Member, Owner

pytestmark = pytest.mark.anyio
EVENTS = Path(__file__).parents[3] / "contracts" / "events"
GUEST = Guest(uuid.uuid4())
MEMBER = Member(uuid.uuid4(), uuid.uuid4())
CONVERSATION, ANSWER, MODEL = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
KEY = RequestKey(uuid.uuid4(), "hash")
DONE = AnswerDone(MODEL, None, "stop", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1")


class Chat:
    def __init__(self, engine: AsyncEngine, cipher: DataKeyCipher) -> None:
        self._engine = engine
        self.conversations = SqlConversationRepository(engine, cipher)
        self.messages = SqlMessageReader(engine, cipher)
        self.saved = SqlSavedConversations(engine, cipher)
        self.answers = SqlAnswerRepository(engine, cipher)

    async def start(self) -> None:
        selection = Selection("trial", None, MODEL, None, None, "none")
        await self.conversations.start(
            NewConversation(CONVERSATION, GUEST, "Başlık", ModelPreference("auto", None)),
            NewTurn(1, uuid.uuid4(), (TextPart("Soru"),), ANSWER, selection),
            KEY,
        )

    async def claim(self) -> None:
        await SqlConversationClaims(self._engine).claim(GUEST, MEMBER)

    async def sees(self, owner: Owner) -> bool:
        """Sohbete ulaşan bütün yollar aynı cevabı vermeli."""
        listed = await self.saved.latest(owner, after=None, limit=10)
        message = await self.messages.get(owner, ANSWER)
        turns = await self.messages.turns(owner, CONVERSATION, before_seq=None, limit=10)
        stopped = await self.answers.request_cancel(owner, ANSWER)
        try:
            await self.conversations.load(owner, CONVERSATION)
            loaded = True
        except ConversationNotFoundError:
            loaded = False
        seen = {bool(listed), message is not None, turns is not None, stopped, loaded}
        assert len(seen) == 1
        return seen.pop()

    async def event(self) -> dict[str, Any]:
        """Yazılan tek olay. Sözleşmedeki şemaya uyduğunu da kontrol eder."""
        async with self._engine.connect() as connection:
            row = (await connection.execute(select(outbox))).one()
        schema = json.loads((EVENTS / "message.completed.v1.json").read_text(encoding="utf-8"))
        Draft202012Validator(
            schema["properties"]["payload"], format_checker=Draft202012Validator.FORMAT_CHECKER
        ).validate(row.payload)
        payload: dict[str, Any] = row.payload
        return payload


@pytest.fixture
async def chat(engine: AsyncEngine, cipher: DataKeyCipher) -> Chat:
    chat = Chat(engine, cipher)
    await chat.start()
    return chat


async def test_misafir_sohbetini_yalnizca_kendisi_gorur(chat: Chat) -> None:
    assert await chat.sees(GUEST)
    assert not await chat.sees(Guest(uuid.uuid4()))
    assert not await chat.sees(MEMBER)
    recorded = await chat.conversations.find_request(GUEST, KEY.key)
    assert recorded is not None
    assert recorded.answer_id == ANSWER


async def test_hesaba_baglanan_sohbeti_artik_yalnizca_uye_gorur(chat: Chat) -> None:
    await chat.claim()

    assert await chat.sees(MEMBER)
    assert not await chat.sees(GUEST)


async def test_baglanmis_sohbeti_ikinci_bir_hesap_alamaz(engine: AsyncEngine, chat: Chat) -> None:
    await chat.claim()
    second = Member(uuid.uuid4(), uuid.uuid4())

    assert await SqlConversationClaims(engine).claim(GUEST, second) == []
    assert await chat.sees(MEMBER)


async def test_misafir_kimligi_calisma_alani_yerine_gecmez(chat: Chat) -> None:
    assert not await chat.sees(Member(GUEST.trial_session_id, uuid.uuid4()))


@pytest.mark.parametrize("claimed", [False, True])
async def test_cevap_akarken_hesaba_baglansa_da_olay_misafirindir(
    chat: Chat, claimed: bool
) -> None:
    if claimed:
        await chat.claim()

    await chat.answers.complete(ANSWER, DONE, "Cevap")

    event = await chat.event()
    assert event["trial_session_id"] == str(GUEST.trial_session_id)
    assert (event["workspace_id"], event["user_id"]) == (None, None)
