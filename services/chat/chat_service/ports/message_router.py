"""Mesaj ne istiyor? Gerçek hali adapters/message_router.py dosyasında (ADR 0018)."""

from collections.abc import Sequence
from typing import Protocol

from chat_service.domain.history import HistoryMessage
from chat_service.domain.route import Route


class MessageRouter(Protocol):
    async def route(self, messages: Sequence[HistoryMessage]) -> Route:
        """Son mesaj görsel istiyor mu ve hangi türden bir iş?

        Cevap alınamazsa hata vermez, NO_ROUTE döner. Mesaj o zaman normal cevaplanır.
        """
        ...
