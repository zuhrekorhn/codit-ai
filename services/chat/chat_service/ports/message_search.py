"""Aramanın okuduğu mesajlar. Gerçek hali adapters/message_search.py dosyasında."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from chat_service.domain.content import Content
from chat_service.domain.history import Role
from chat_service.domain.owner import Member


@dataclass(frozen=True)
class SearchCandidate:
    """Aranabilecek bir mesaj, metni okunmadan önce."""

    id: uuid.UUID
    conversation_id: uuid.UUID
    seq: int
    role: Role
    # Şifreli metnin bayt sayısı.
    size: int


class SearchableMessages(Protocol):
    """Yalnızca kullanıcının silinmemiş sohbetlerine bakar."""

    async def conversations(self, owner: Member, limit: int) -> list[uuid.UUID]:
        """En son konuşulan önce."""
        ...

    async def candidates(
        self, owner: Member, conversation_ids: Sequence[uuid.UUID]
    ) -> list[SearchCandidate]:
        """Sorular ve biten metin cevapları. Sohbetler verilen sırada, mesajlar yeniden eskiye.

        Bir sıranın cevapları sorusundan önce, yeni sürüm eski sürümden önce gelir. Görsel cevapları
        gelmez, içeriklerinde kullanıcının görmediği tarif vardır.
        """
        ...

    async def contents(
        self, owner: Member, message_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, Content]:
        """Metni çözülemeyen ya da bu arada silinen mesaj sonuçta olmaz."""
        ...

    async def titles(
        self, owner: Member, conversation_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, str]:
        """Bu arada silinen sohbet sonuçta olmaz."""
        ...
