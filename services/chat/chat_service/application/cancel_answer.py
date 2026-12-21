"""Akan cevabı durdurma (services/chat/SCHEMA.md, cancel_requested_at alanı).

Durdurma isteği servisin başka bir kopyasına düşebilir. Bu yüzden istek tabloya yazılır. Cevabın
son durumunu ise yalnızca onu üreten süreç yazar.
"""

import asyncio
import logging
import uuid
from collections.abc import Collection
from contextvars import Context

from chat_service.application.read_messages import ReadMessages
from chat_service.domain.message import CannotCancelError, StoredMessage
from chat_service.domain.owner import Owner
from chat_service.ports.answers import (
    AnswerCancellations,
    AnswerRepository,
    StorageUnavailableError,
)
from chat_service.ports.model_service import ModelService

logger = logging.getLogger(__name__)


class CancelAnswer:
    def __init__(
        self, cancellations: AnswerCancellations, model: ModelService, read: ReadMessages
    ) -> None:
        self._cancellations = cancellations
        self._model = model
        self._read = read

    async def __call__(self, owner: Owner, message_id: uuid.UUID) -> StoredMessage:
        """Durdurmayı ister ve mesajın o anki halini döner. Bitmiş cevapta bir şey yapmaz.

        Mesaj yoksa MessageNotFoundError, bekleyen görselse CannotCancelError verir.
        """
        if await self._cancellations.request_cancel(owner, message_id):
            await self._model.cancel(message_id)
        message = await self._read.one(owner, message_id)
        if message.is_open and message.image is not None:
            raise CannotCancelError
        return message


class CancellationWatch:
    """Bu süreçte akan cevapların durdurulması istendi mi diye tabloya düzenli bakar.

    İstenmişse model'in durdurma ucunu bir kez daha çağırır. İsteği alan kopya bunu zaten yaptı,
    ama o sırada çökmüş olabilir. Cevabı model bitirir, buradan hiçbir bağlantı kesilmez.
    """

    def __init__(
        self,
        model: ModelService,
        answers: AnswerRepository,
        *,
        poll_seconds: float,
        query_timeout: float,
    ) -> None:
        self._model = model
        self._answers = answers
        self._poll_seconds = poll_seconds
        self._query_timeout = query_timeout
        self._watched: set[uuid.UUID] = set()
        self._polling: asyncio.Task[None] | None = None

    def add(self, answer_id: uuid.UUID) -> None:
        self._watched.add(answer_id)
        if self._polling is None or self._polling.done():
            # Görev birçok cevaba bakar. Boş Context olmasa onu başlatan isteğin izine yazılırdı.
            self._polling = asyncio.create_task(
                self._poll(), name="cancellation-watch", context=Context()
            )

    def remove(self, answer_id: uuid.UUID) -> None:
        self._watched.discard(answer_id)

    async def close(self, wait_seconds: float) -> None:
        """Bakmayı bırakır. İptal edilemeyen bir sorguyu en fazla wait_seconds bekler."""
        if self._polling is not None and not self._polling.done():
            self._polling.cancel()
            await asyncio.wait([self._polling], timeout=wait_seconds)

    async def _poll(self) -> None:
        """İzlenen cevap kalmayınca biter, boşuna sorgu atmaz."""
        while self._watched:
            await asyncio.sleep(self._poll_seconds)
            try:
                cancelled = await self._find_cancelled()
                self._watched.difference_update(cancelled)
                await asyncio.gather(*(self._model.cancel(answer_id) for answer_id in cancelled))
            except (StorageUnavailableError, TimeoutError):
                logger.warning("answer.cancel_poll_failed")
            except Exception:
                # Arka plandaki görevin hatasını kimse görmez. Bakmaya yine de devam eder.
                logger.exception("answer.cancel_poll_failed")

    async def _find_cancelled(self) -> Collection[uuid.UUID]:
        if not self._watched:
            return ()
        async with asyncio.timeout(self._query_timeout):
            return await self._answers.find_cancelled(tuple(self._watched))
