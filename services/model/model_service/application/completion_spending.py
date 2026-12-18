"""Cevabın harcamasını yazmak ve chat sorunca okumak (#404)."""

import asyncio
import dataclasses
import logging
import uuid
from collections.abc import Callable

from model_service.domain.spending import CompletionSpending
from model_service.ports.spendings import CompletionSpendings, SpendingsUnavailableError

logger = logging.getLogger(__name__)


class SpendingRecord:
    """Tek bir cevabın harcama kaydı. Yazılamazsa cevap durmaz, hata log'a düşer.

    Cevap akarken ve bitince kaydı ayrı bir görev yazar. Cevabı üreten görev onu beklemez.
    Bağlantı kopunca o görev iptal edilir, son yazma onun içinde olsaydı yarıda kalırdı.
    Yazan tek görev olduğu için eski bir tahmin son tutarın üstüne gelmez.
    """

    def __init__(
        self, spendings: CompletionSpendings, message_id: uuid.UUID, refresh_seconds: float
    ) -> None:
        self._spendings = spendings
        self._message_id = message_id
        self._refresh_seconds = refresh_seconds
        self._estimate: Callable[[], CompletionSpending] | None = None
        self._last: CompletionSpending | None = None
        self._final: asyncio.Future[CompletionSpending] = asyncio.Future()
        self.writing = asyncio.create_task(self._keep_written())

    @property
    def finished(self) -> bool:
        return self._final.done()

    async def call_starts(self, estimate: Callable[[], CompletionSpending]) -> None:
        """Denemenin tahminini istek gitmeden yazar. Deneme sürdükçe tahmin yeniden alınır."""
        self._last = estimate()
        await self._write(self._last)
        self._estimate = estimate

    def call_ended(self) -> None:
        """Deneme sonuç vermeden bitti, kaydı yenilenmez. Tutarı artık ek tutardadır."""
        self._estimate = None

    def finish(self, spending: CompletionSpending) -> None:
        """Son tutarı bildirir ve beklemez. Cevap başına bir kez çağrılır."""
        self._final.set_result(spending)

    async def written(self) -> None:
        """Son tutarın yazılmasını bekler. Bekleyen iptal edilse de yazma sürer."""
        await asyncio.shield(self.writing)

    async def _keep_written(self) -> None:
        while not self._final.done():
            await asyncio.wait([self._final], timeout=self._refresh_seconds)
            if not self._final.done() and self._estimate is not None:
                await self._refresh(self._estimate())
        await self._write(self._final.result())

    async def _refresh(self, spending: CompletionSpending) -> None:
        """Model susuyorsa tutar değişmez, aynı kayıt yeniden yazılmaz."""
        if self._last is not None and _same_cost(self._last, spending):
            return
        self._last = spending
        await self._write(spending)

    async def _write(self, spending: CompletionSpending) -> None:
        try:
            await self._spendings.save(self._message_id, spending)
        except SpendingsUnavailableError as error:
            logger.error(
                "spending.not_saved",
                extra={
                    "message_id": str(self._message_id),
                    "state": spending.state,
                    "error": str(error),
                },
            )


def _same_cost(one: CompletionSpending, other: CompletionSpending) -> bool:
    return dataclasses.replace(one, latency_ms=other.latency_ms) == other


class SpendingRecords:
    """Süreçteki açık kayıtlar. Servis kapanırken son yazmaları buradan beklenir."""

    def __init__(self, spendings: CompletionSpendings, refresh_seconds: float) -> None:
        self._spendings = spendings
        self._refresh_seconds = refresh_seconds
        # asyncio görevleri zayıf tutar. Burada durmayan görev bitmeden silinebilirdi.
        self._writing: set[asyncio.Task[None]] = set()

    def open(self, message_id: uuid.UUID) -> SpendingRecord:
        """Cevap akmaya başlarken açılır."""
        record = SpendingRecord(self._spendings, message_id, self._refresh_seconds)
        self._writing.add(record.writing)
        record.writing.add_done_callback(self._writing.discard)
        return record

    async def close(self, seconds: float) -> None:
        if not self._writing:
            return
        _, late = await asyncio.wait(self._writing, timeout=seconds)
        if late:
            logger.error("spending.not_finished", extra={"count": len(late)})


class ReadSpending:
    def __init__(self, spendings: CompletionSpendings) -> None:
        self._spendings = spendings

    async def __call__(self, message_id: uuid.UUID) -> CompletionSpending | None:
        return await self._spendings.load(message_id)
