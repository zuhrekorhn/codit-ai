"""Cevabın harcamasını yazmak ve chat sorunca okumak (#404)."""

import logging
import uuid

from model_service.domain.spending import CompletionSpending
from model_service.ports.spendings import CompletionSpendings, SpendingsUnavailableError

logger = logging.getLogger(__name__)


class SpendingRecord:
    """Tek bir cevabın harcama kaydı. Yazılamazsa cevap durmaz, hata log'a düşer."""

    def __init__(self, spendings: CompletionSpendings, message_id: uuid.UUID) -> None:
        self._spendings = spendings
        self._message_id = message_id

    async def save(self, spending: CompletionSpending) -> None:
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


class ReadSpending:
    def __init__(self, spendings: CompletionSpendings) -> None:
        self._spendings = spendings

    async def __call__(self, message_id: uuid.UUID) -> CompletionSpending | None:
        return await self._spendings.load(message_id)
