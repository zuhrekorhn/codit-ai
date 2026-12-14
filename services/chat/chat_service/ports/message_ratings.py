"""Cevapların beğenilerinin saklanması. Gerçek hali adapters/message_ratings.py dosyasında."""

import uuid
from typing import Protocol

from chat_service.domain.message import Rating


class MessageRatings(Protocol):
    async def set(self, message_id: uuid.UUID, rating: Rating | None) -> None:
        """Seçimi yazar, eskisinin yerine geçer. None ise seçimi siler.

        Mesajın kimin olduğuna bakmaz, onu çağıran denetler.
        """
        ...
