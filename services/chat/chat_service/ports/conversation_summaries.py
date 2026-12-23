"""Uzun sohbetin özetleri (ADR 0020). Gerçek hali adapters/conversation_summaries.py dosyasında."""

import uuid
from collections.abc import Sequence
from datetime import datetime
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

    async def claim(self, conversation_id: uuid.UUID) -> datetime | None:
        """Sohbeti özetlemek için ayırır. Başka bir kopya özetliyorsa ya da sohbet silindiyse None.

        Dönen değer finish'e verilir. Süreç çökerse ayırma birkaç dakikada kendiliğinden düşer.
        """
        ...

    async def finish(
        self, conversation_id: uuid.UUID, claim: datetime, sections: Sequence[SummarySection]
    ) -> None:
        """Çıkan özetleri yazar ve ayırmayı kaldırır. sections boş olabilir.

        Sohbet bu arada silindiyse ya da bölümler yazılı özetlerin devamı değilse yazılmaz.
        """
        ...
