"""Uzun sohbetin özetleri (ADR 0020). Gerçek hali adapters/conversation_summaries.py dosyasında."""

import uuid
from typing import Protocol

from chat_service.domain.summary import SummarySection


class ConversationSummaries(Protocol):
    """Sohbetin sahibine bakmaz, çağıran önce sohbeti okumuş olmalıdır."""

    async def sections(self, conversation_id: uuid.UUID) -> list[SummarySection]:
        """Sohbetin bütün özetleri, eskiden yeniye."""
        ...

    async def activate(self, conversation_id: uuid.UUID, to_seq: int) -> None:
        """to_seq'e kadarki özetlerin artık modele gittiğini yazar."""
        ...
