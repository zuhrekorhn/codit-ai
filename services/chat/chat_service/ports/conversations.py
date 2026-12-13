"""Sohbetlerin ve mesajların saklanması. Gerçek hali adapters/conversations.py dosyasında."""

import uuid
from typing import Protocol

from chat_service.domain.conversation import (
    ConversationState,
    NewConversation,
    NewTurn,
    NewVersion,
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
        self,
        workspace_id: uuid.UUID,
        conversation_id: uuid.UUID,
        turn: NewTurn,
        key: RequestKey,
        *,
        after: uuid.UUID,
    ) -> None:
        """Var olan sohbete yeni sırayı ekler.

        after, geçmiş okunduğunda sohbetin son cevabıdır. Son cevap artık o değilse
        AnswerInProgressError verir. Sohbet yoksa ConversationNotFoundError, anahtar kullanıldıysa
        RequestAlreadyRecordedError verir. Hatada hiçbir şey yazılmaz.
        """
        ...

    async def add_version(
        self,
        workspace_id: uuid.UUID,
        conversation_id: uuid.UUID,
        version: NewVersion,
        key: RequestKey,
        *,
        after: uuid.UUID,
    ) -> None:
        """Son sıraya cevabın yeni sürümünü ekler. after ve hatalar add_turn'dekiyle aynıdır."""
        ...
