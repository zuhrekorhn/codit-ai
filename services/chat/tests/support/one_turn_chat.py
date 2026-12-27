"""Tek sorulu bir sohbet: beğenme ve şikâyet testleri aynı sohbeti kullanır."""

import uuid

from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.answers import SqlAnswerRepository
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.domain.completion import AnswerDone, AnswerFailed
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    NewVersion,
    RequestKey,
    Selection,
)
from chat_service.domain.owner import Member

WORKSPACE, CONVERSATION, MODEL = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
OWNER = Member(WORKSPACE, uuid.uuid4())
QUESTION, FIRST, SECOND = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
SELECTION = Selection("auto", None, MODEL, None, None, "none")
DONE = AnswerDone(MODEL, None, "stop", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1")
CANCELLED = AnswerDone(
    MODEL, None, "cancelled", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1"
)


class Chat:
    """Tek sorulu sohbet. İlk cevabı (FIRST) hâlâ açıktır, test istediği sonuçla kapatır."""

    def __init__(self, engine: AsyncEngine, cipher: DataKeyCipher) -> None:
        self._conversations = SqlConversationRepository(engine, cipher)
        self._answers = SqlAnswerRepository(engine, cipher)

    async def start(self) -> None:
        auto = ModelPreference("auto", None)
        await self._conversations.start(
            NewConversation(CONVERSATION, Member(WORKSPACE, uuid.uuid4()), "Başlık", auto),
            NewTurn(1, QUESTION, (TextPart("Soru"),), FIRST, SELECTION),
            RequestKey(uuid.uuid4(), "hash"),
        )

    async def finish(
        self, answer_id: uuid.UUID, result: AnswerDone | AnswerFailed = DONE, text: str = "Cevap"
    ) -> None:
        if isinstance(result, AnswerDone):
            await self._answers.complete(answer_id, result, text)
        else:
            await self._answers.fail(answer_id, result)

    async def regenerate(self) -> None:
        await self._conversations.add_version(
            OWNER,
            CONVERSATION,
            NewVersion(1, 2, SECOND, SELECTION),
            RequestKey(uuid.uuid4(), "hash"),
            after=FIRST,
        )
        await self.finish(SECOND, text="Yeni cevap")
