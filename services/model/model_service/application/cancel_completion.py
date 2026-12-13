"""Durdurma: işareti koymak ve cevap üretilirken ona bakmak.

Durdurma isteği servisin başka bir kopyasına düşebilir. Bu yüzden cevabı doğrudan durdurmaz,
ortak kayda bir işaret koyar. Cevabı üreten süreç işarete düzenli bakar ve kendisi durur.
"""

import asyncio
import logging
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from model_service.ports.cancellations import (
    CancellationsUnavailableError,
    CompletionCancellations,
)

logger = logging.getLogger(__name__)


class CancelCompletion:
    def __init__(self, cancellations: CompletionCancellations) -> None:
        self._cancellations = cancellations

    async def __call__(self, message_id: uuid.UUID) -> None:
        await self._cancellations.request(message_id)


class CompletionCancelledError(Exception):
    """Kullanıcı cevabı durdurdu."""


class CancellationWatch:
    """Tek bir cevabın durdurma işaretini izler.

    İşarete bakılamazsa cevap durmaz, sonuna kadar üretilir. Tutar rezervin içinde kalır.
    """

    def __init__(
        self, cancellations: CompletionCancellations, message_id: uuid.UUID, poll_seconds: float
    ) -> None:
        self._cancellations = cancellations
        self._message_id = message_id
        self._poll_seconds = poll_seconds
        self._cancelled = False
        self._failure_logged = False
        self._waiting: asyncio.Timeout | None = None

    @asynccontextmanager
    async def running(self) -> AsyncGenerator[None]:
        """İçerideki iş sürerken işarete arka planda bakılır."""
        poll = asyncio.create_task(self._poll())
        try:
            yield
        finally:
            poll.cancel()
            await asyncio.gather(poll, return_exceptions=True)

    async def check(self) -> None:
        """İşarete hemen bakar, konmuşsa CompletionCancelledError fırlatır."""
        await self._look()
        if self._cancelled:
            raise CompletionCancelledError

    @asynccontextmanager
    async def limit(self, seconds: float) -> AsyncGenerator[None]:
        """İçerideki bekleyişi durdurmada CompletionCancelledError, süre dolunca TimeoutError keser.

        Bekleyiş başka bir görevde değil çağıranın görevinde kalır. Durdurma, kurulu sürenin
        sonunu şimdiye çekerek onu uyandırır.
        """
        if self._cancelled:
            raise CompletionCancelledError
        try:
            async with asyncio.timeout(seconds) as self._waiting:
                yield
        except TimeoutError:
            if self._cancelled:
                raise CompletionCancelledError from None
            raise
        finally:
            self._waiting = None

    async def _poll(self) -> None:
        while not self._cancelled:
            await asyncio.sleep(self._poll_seconds)
            await self._look()
        # expired: süre tam bu anda dolduysa bekleyiş zaten uyanıyor.
        if self._waiting is not None and not self._waiting.expired():
            self._waiting.reschedule(asyncio.get_running_loop().time())

    async def _look(self) -> None:
        if self._cancelled:
            return
        try:
            self._cancelled = await self._cancellations.requested(self._message_id)
        except CancellationsUnavailableError as error:
            if not self._failure_logged:
                self._failure_logged = True
                logger.warning(
                    "cancellations.unavailable",
                    extra={"message_id": str(self._message_id), "error": str(error)},
                )
