"""Mesaj görsel istiyor mu? Gerçek hali adapters/image_requests.py dosyasında (ADR 0018)."""

from collections.abc import Sequence
from typing import Protocol

from chat_service.domain.history import HistoryMessage


class ImageRequests(Protocol):
    async def drawing(self, messages: Sequence[HistoryMessage]) -> str | None:
        """Son mesaj görsel istiyorsa çizimin tarifi, istemiyorsa None.

        Cevap alınamazsa hata vermez, None döner. Mesaj o zaman normal cevaplanır.
        """
        ...
