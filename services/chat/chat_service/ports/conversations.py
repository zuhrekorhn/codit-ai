"""Sohbetlerin ve mesajların saklanması. Gerçek hali adapters/conversations.py dosyasında."""

import uuid
from typing import Protocol

from chat_service.domain.conversation import (
    ConversationState,
    NewConversation,
    NewTurn,
    RecordedRequest,
    RequestKey,
)


class ConversationRepository(Protocol):
    async def find_request(
        self, workspace_id: uuid.UUID, key: uuid.UUID
    ) -> RecordedRequest | None: ...

    async def load(self, workspace_id: uuid.UUID, conversation_id: uuid.UUID) -> ConversationState:
        """Sohbet bu alanda yoksa ya da silinmişse ConversationNotFoundError verir."""
        ...

    async def start(self, conversation: NewConversation, turn: NewTurn, key: RequestKey) -> None:
        """Sohbeti ilk sırasıyla birlikte kaydeder.

        Anahtar daha önce kullanıldıysa RequestAlreadyRecordedError verir ve hiçbir şey yazmaz.
        """
        ...

    async def add_turn(
        self, workspace_id: uuid.UUID, conversation_id: uuid.UUID, turn: NewTurn, key: RequestKey
    ) -> None:
        """Var olan sohbete yeni sırayı ekler.

        Sohbet yoksa ConversationNotFoundError, anahtar kullanıldıysa RequestAlreadyRecordedError,
        sohbet bu arada ilerlediyse AnswerInProgressError verir. Hatada hiçbir şey yazılmaz.
        """
        ...
