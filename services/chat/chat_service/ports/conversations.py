"""Sohbetlerin ve mesajların saklanması. Gerçek hali adapters/conversations.py dosyasında."""

import uuid
from typing import Protocol

from chat_service.domain.conversation import (
    NewConversation,
    NewTurn,
    RecordedRequest,
    RequestKey,
)


class ConversationRepository(Protocol):
    async def find_request(
        self, workspace_id: uuid.UUID, key: uuid.UUID
    ) -> RecordedRequest | None: ...

    async def start(self, conversation: NewConversation, turn: NewTurn, key: RequestKey) -> None:
        """Sohbeti ilk sırasıyla birlikte kaydeder.

        Anahtar daha önce kullanıldıysa RequestAlreadyRecordedError verir ve hiçbir şey yazmaz.
        """
        ...
