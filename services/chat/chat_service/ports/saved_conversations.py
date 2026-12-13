"""Kayıtlı sohbetlerin okunması. Gerçek hali adapters/saved_conversations.py dosyasında."""

import uuid
from typing import Protocol

from chat_service.domain.conversation import Conversation, ListPosition


class SavedConversations(Protocol):
    """Başka çalışma alanının ya da silinmiş sohbet bulunmamış sayılır."""

    async def latest(
        self, workspace_id: uuid.UUID, *, after: ListPosition | None, limit: int
    ) -> list[Conversation]:
        """En son konuşulandan başlayarak en çok limit sohbet.

        after verilirse listede ondan sonra gelen sohbetler döner.
        """
        ...

    async def get(
        self, workspace_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> Conversation | None: ...
