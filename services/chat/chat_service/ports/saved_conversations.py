"""Kayıtlı sohbetlerin okunması, değiştirilmesi ve silinmesi.

Gerçek hali adapters/saved_conversations.py dosyasında."""

import uuid
from collections.abc import AsyncGenerator
from datetime import timedelta
from typing import Protocol

from chat_service.domain.conversation import Conversation, ConversationChange, ListPosition
from chat_service.domain.owner import Owner


class SavedConversations(Protocol):
    """Sohbet yoksa, silinmişse ya da başka bir alanınsa ConversationNotFoundError verir."""

    async def latest(
        self, owner: Owner, *, after: ListPosition | None, limit: int
    ) -> list[Conversation]:
        """En son konuşulandan başlayarak en çok limit sohbet.

        after verilirse listede ondan sonra gelen sohbetler döner.
        """
        ...

    def scan(self, owner: Owner, *, limit: int) -> AsyncGenerator[Conversation]:
        """Aramada bakılacak sohbetler, en son konuşulandan başlayarak en çok limit tane.

        Başlığı çözülemeyen sohbet atlanır, tek bir bozuk satır aramayı durdurmaz.
        """
        ...

    async def get(self, owner: Owner, conversation_id: uuid.UUID) -> Conversation: ...

    async def update(
        self, owner: Owner, conversation_id: uuid.UUID, change: ConversationChange
    ) -> Conversation:
        """Değişikliği yazar ve yeni hali döner. Sohbetin listedeki yeri değişmez.

        Değişiklik sohbetin o anki tercihine uymuyorsa ModelRequiredError verir, hiçbir şey yazmaz.
        """
        ...

    async def delete(
        self, owner: Owner, conversation_id: uuid.UUID, keep_for: timedelta
    ) -> uuid.UUID | None:
        """Sohbeti gizler, kalıcı silme zamanını yazar ve akan cevabın durdurulmasını ister.

        Akan cevap varsa kimliğini döner. Zaten silinmiş sohbette hiçbir şey yapmaz.
        """
        ...
