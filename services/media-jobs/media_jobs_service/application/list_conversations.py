"""listConversationsWithMedia: chat'in karşılaştırdığı görselli sohbetler."""

from dataclasses import dataclass
from datetime import datetime

from media_jobs_service.ports.media_conversations import MediaConversation, MediaConversations


@dataclass(frozen=True)
class ConversationPage:
    items: list[MediaConversation]
    # Doluysa sonraki sayfa bu sohbetten sonra başlar.
    next_after: MediaConversation | None


class ListMediaConversations:
    def __init__(self, conversations: MediaConversations) -> None:
        self._conversations = conversations

    async def __call__(
        self, created_before: datetime, *, after: MediaConversation | None, limit: int
    ) -> ConversationPage:
        # Bir fazlası istenir. Gelirse liste bitmemiştir.
        found = await self._conversations.older_than(created_before, after=after, limit=limit + 1)
        items = found[:limit]
        return ConversationPage(items, items[-1] if len(found) > limit else None)
