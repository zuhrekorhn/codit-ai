"""Kayıtlı sohbetlerin okunması, değiştirilmesi ve silinmesi.

Gerçek hali adapters/saved_conversations.py dosyasında."""

import uuid
from datetime import timedelta
from typing import Protocol

from chat_service.domain.conversation import Conversation, ConversationChange, ListPosition


class SavedConversations(Protocol):
    """Sohbet yoksa, silinmişse ya da başka bir alanınsa ConversationNotFoundError verir."""

    async def latest(
        self, workspace_id: uuid.UUID, *, after: ListPosition | None, limit: int
    ) -> list[Conversation]:
        """En son konuşulandan başlayarak en çok limit sohbet.

        after verilirse listede ondan sonra gelen sohbetler döner.
        """
        ...

    async def get(self, workspace_id: uuid.UUID, conversation_id: uuid.UUID) -> Conversation: ...

    async def update(
        self, workspace_id: uuid.UUID, conversation_id: uuid.UUID, change: ConversationChange
    ) -> Conversation:
        """Değişikliği yazar ve yeni hali döner. Sohbetin listedeki yeri değişmez.

        Değişiklik sohbetin o anki tercihine uymuyorsa ModelRequiredError verir, hiçbir şey yazmaz.
        """
        ...

    async def delete(
        self, workspace_id: uuid.UUID, conversation_id: uuid.UUID, keep_for: timedelta
    ) -> uuid.UUID | None:
        """Sohbeti gizler, kalıcı silme zamanını yazar ve akan cevabın durdurulmasını ister.

        Akan cevap varsa kimliğini döner. Zaten silinmiş sohbette hiçbir şey yapmaz.
        """
        ...
