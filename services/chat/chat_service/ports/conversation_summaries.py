"""Uzun sohbetin özetleri (ADR 0020). Gerçek hali adapters/conversation_summaries.py dosyasında."""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from chat_service.domain.context import StoredContext
from chat_service.domain.owner import Owner
from chat_service.domain.summary import SummarySection


class ConversationSummaries(Protocol):
    """context dışındakiler sohbetin sahibine bakmaz, çağıran önce sohbeti okumuş olmalıdır."""

    async def context(self, owner: Owner, conversation_id: uuid.UUID) -> StoredContext | None:
        """Sohbetin boyları ve özetlerinin durumu. Şifre açılmaz. Sohbet yoksa None."""
        ...

    async def sections(self, conversation_id: uuid.UUID) -> list[SummarySection]:
        """Sohbetin bütün özetleri, eskiden yeniye."""
        ...

    async def activate(self, conversation_id: uuid.UUID, to_seq: int) -> None:
        """to_seq'e kadarki özetlerin artık modele gittiğini yazar."""
        ...

    async def claim(self, conversation_id: uuid.UUID, *, use_now: bool = False) -> datetime | None:
        """Sohbeti özetlemek için ayırır. Başka bir kopya özetliyorsa ya da sohbet silindiyse None.

        use_now verilirse çıkan özetler sohbet dolmadan kullanılır. Başka bir kopya özetliyorsa
        istek ona iletilir.

        Dönen değer finish'e verilir. Süreç çökerse ayırma birkaç dakikada kendiliğinden düşer.
        """
        ...

    async def finish(
        self, conversation_id: uuid.UUID, claim: datetime, sections: Sequence[SummarySection]
    ) -> None:
        """Çıkan özetleri yazar ve ayırmayı kaldırır. sections boş olabilir.

        Kullanıcı "Topla" dediyse sohbetin bütün özetleri kullanılmaya başlar.

        Sohbet bu arada silindiyse ya da bölümler yazılı özetlerin devamı değilse yazılmaz.
        """
        ...
