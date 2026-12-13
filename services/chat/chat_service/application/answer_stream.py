"""Üretici ile izleyen istek arasındaki kuyruk (ADR 0011)."""

import asyncio
from collections.abc import AsyncGenerator

from chat_service.domain.completion import AnswerDone, AnswerFailed, TextChunk

AnswerEvent = TextChunk | AnswerDone | AnswerFailed


class AnswerStream:
    """Üretici yazar, HTTP isteği okur. Üretici okuyanı hiç beklemez."""

    def __init__(self, max_waiting: int) -> None:
        self._queue: asyncio.Queue[AnswerEvent | None] = asyncio.Queue()
        self._max_waiting = max_waiting
        self._closed = False

    def publish(self, event: AnswerEvent) -> None:
        """Okuyan yetişemiyorsa ya da gittiyse olay atılır."""
        if self._closed:
            return
        if self._queue.qsize() >= self._max_waiting:
            self.close()
            return
        self._queue.put_nowait(event)

    def close(self) -> None:
        """Akışı bitirir. Okuyan, kuyrukta bekleyenleri alır ve sonra durur.

        Sonuç gelmeden biten akışı arayüz kopan bağlantı sayar ve mesajı kimliğiyle okur.
        """
        if not self._closed:
            self._closed = True
            self._queue.put_nowait(None)

    async def events(self) -> AsyncGenerator[AnswerEvent]:
        try:
            while (event := await self._queue.get()) is not None:
                yield event
        finally:
            # Okuyan gitti. Bundan sonra gelen parçalar bellekte birikmez.
            self._closed = True
