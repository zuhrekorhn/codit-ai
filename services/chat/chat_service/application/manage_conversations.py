"""Kullanıcının sohbetlerini listeleme ve okuma."""

import uuid
from dataclasses import dataclass

from chat_service.domain.conversation import (
    Conversation,
    ConversationNotFoundError,
    ListPosition,
)
from chat_service.ports.saved_conversations import SavedConversations


@dataclass(frozen=True)
class ConversationPage:
    items: list[Conversation]
    # Sonraki sayfa bu sohbetin ardından başlar. None: liste bitti.
    next_after: ListPosition | None


class ManageConversations:
    def __init__(self, saved: SavedConversations) -> None:
        self._saved = saved

    async def page(
        self, workspace_id: uuid.UUID, *, after: ListPosition | None, limit: int
    ) -> ConversationPage:
        """Çalışma alanının sohbetleri, en son konuşulan üstte."""
        # Bir sohbet fazla istenir, böylece başka sayfa olup olmadığı anlaşılır.
        found = await self._saved.latest(workspace_id, after=after, limit=limit + 1)
        shown = found[:limit]
        return ConversationPage(shown, shown[-1].position if len(found) > limit else None)

    async def one(self, workspace_id: uuid.UUID, conversation_id: uuid.UUID) -> Conversation:
        conversation = await self._saved.get(workspace_id, conversation_id)
        if conversation is None:
            raise ConversationNotFoundError
        return conversation
