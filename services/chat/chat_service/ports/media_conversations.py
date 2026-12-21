"""media-jobs'taki görselli sohbetler ve chat'teki karşılıkları (günlük karşılaştırma).

Bir conversation.purged olayı kaybolursa ya da ölü mektup kuyruğunda kalırsa sohbetin görselleri
silinmez. chat-worker günde bir media-jobs'un listesini kendi sohbetleriyle karşılaştırır.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


class MediaJobsUnavailableError(Exception):
    """media-jobs cevap vermedi."""


@dataclass(frozen=True)
class MediaConversation:
    conversation_id: uuid.UUID
    workspace_id: uuid.UUID


@dataclass(frozen=True)
class MediaConversationPage:
    items: list[MediaConversation]
    # None ise liste bitti.
    next_cursor: str | None


class MediaConversationList(Protocol):
    async def page(self, created_before: datetime, cursor: str | None) -> MediaConversationPage:
        """listConversationsWithMedia'nın bir sayfası. Cevap gelmezse MediaJobsUnavailableError."""
        ...


class ConversationRecords(Protocol):
    async def existing(self, conversations: list[MediaConversation]) -> set[MediaConversation]:
        """Verilenlerden chat'te hâlâ duran sohbetler. Kullanıcının sildiği ama kalıcı silinmemiş
        sohbet de durur sayılır, 30 gün içinde geri getirilebilir."""
        ...

    async def republish(self, conversations: list[MediaConversation]) -> None:
        """Her sohbet için conversation.purged olayını tek transaction'da yazar."""
        ...
