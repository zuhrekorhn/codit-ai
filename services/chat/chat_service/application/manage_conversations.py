"""Kullanıcının sohbetlerini listeleme, okuma, değiştirme ve silme."""

import uuid
from dataclasses import dataclass
from datetime import timedelta

from chat_service.domain.conversation import (
    Conversation,
    ConversationChange,
    ListPosition,
)
from chat_service.ports.model_service import ModelService
from chat_service.ports.saved_conversations import SavedConversations

# Silinen sohbet bu süre boyunca geri getirilebilir, sonra kalıcı olarak silinir. Öneri,
# KVKK danışmanıyla netleşecek (services/chat/SCHEMA.md, "Silme").
DELETED_KEPT_FOR = timedelta(days=30)


@dataclass(frozen=True)
class ConversationPage:
    items: list[Conversation]
    # Sonraki sayfa bu sohbetin ardından başlar. None: liste bitti.
    next_after: ListPosition | None


class ManageConversations:
    """Sohbet bulunamazsa metotlar ConversationNotFoundError verir."""

    def __init__(self, saved: SavedConversations, model: ModelService) -> None:
        self._saved = saved
        self._model = model

    async def page(
        self, workspace_id: uuid.UUID, *, after: ListPosition | None, limit: int
    ) -> ConversationPage:
        """Çalışma alanının sohbetleri, en son konuşulan üstte."""
        # Bir sohbet fazla istenir, böylece başka sayfa olup olmadığı anlaşılır.
        found = await self._saved.latest(workspace_id, after=after, limit=limit + 1)
        shown = found[:limit]
        return ConversationPage(shown, shown[-1].position if len(found) > limit else None)

    async def one(self, workspace_id: uuid.UUID, conversation_id: uuid.UUID) -> Conversation:
        return await self._saved.get(workspace_id, conversation_id)

    async def change(
        self, workspace_id: uuid.UUID, conversation_id: uuid.UUID, change: ConversationChange
    ) -> Conversation:
        """Başlığı ya da model seçimini değiştirir. Seçim sonraki mesajdan itibaren geçerlidir."""
        return await self._saved.update(workspace_id, conversation_id, change)

    async def delete(self, workspace_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
        """Sohbeti siler ve akan cevabını durdurur. Tekrar çağrılırsa bir şey yapmaz."""
        answer_id = await self._saved.delete(workspace_id, conversation_id, DELETED_KEPT_FOR)
        if answer_id is not None:
            await self._model.cancel(answer_id)
