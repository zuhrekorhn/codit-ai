"""Cevabın harcamasını yazmak ve chat sorunca okumak (#404)."""

import asyncio
import logging
import uuid

from model_service.domain.spending import CompletionSpending
from model_service.ports.spendings import CompletionSpendings, SpendingsUnavailableError

logger = logging.getLogger(__name__)


class SpendingRecord:
    """Tek bir cevabın harcama kaydı. Yazılamazsa cevap durmaz, hata log'a düşer.

    Son tutarı ayrı bir görev yazar. Bağlantı kopunca cevabı üreten görev iptal edilir ve
    içindeki yazma yarıda kalırdı.
    """

    def __init__(self, spendings: CompletionSpendings, message_id: uuid.UUID) -> None:
        self._spendings = spendings
        self._message_id = message_id
        self._final: asyncio.Future[CompletionSpending] = asyncio.Future()
        self.writing = asyncio.create_task(self._write_final())

    @property
    def finished(self) -> bool:
        return self._final.done()

    async def running(self, spending: CompletionSpending) -> None:
        """Süren denemenin tahminini yazar."""
        await self._write(spending)

    def finish(self, spending: CompletionSpending) -> None:
        """Son tutarı bildirir ve beklemez. Cevap başına bir kez çağrılır."""
        self._final.set_result(spending)

    async def written(self) -> None:
        """Son tutarın yazılmasını bekler. Bekleyen iptal edilse de yazma sürer."""
        await asyncio.shield(self.writing)

    async def _write_final(self) -> None:
        await self._write(await self._final)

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


class SpendingRecords:
    """Süreçteki açık kayıtlar. Servis kapanırken son yazmaları buradan beklenir."""

    def __init__(self, spendings: CompletionSpendings) -> None:
        self._spendings = spendings
        # asyncio görevleri zayıf tutar. Burada durmayan görev bitmeden silinebilirdi.
        self._writing: set[asyncio.Task[None]] = set()

    def open(self, message_id: uuid.UUID) -> SpendingRecord:
        """Cevap akmaya başlarken açılır."""
        record = SpendingRecord(self._spendings, message_id)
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
