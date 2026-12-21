"""Görselli sohbetler. chat'in günlük karşılaştırması bunu okur (contracts/events/README.md)."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, order=True)
class MediaConversation:
    conversation_id: uuid.UUID
    workspace_id: uuid.UUID


class MediaConversations(Protocol):
    async def older_than(
        self, created_before: datetime, *, after: MediaConversation | None, limit: int
    ) -> list[MediaConversation]:
        """Son işi created_before'dan eski sohbetler, sohbet kimliğine göre sıralı, after'dan
        sonrakiler. Silinen sohbetler ve silinen hesapların sohbetleri dönmez."""
        ...
