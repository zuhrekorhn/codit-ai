"""Üretilen cevabın durumunun saklanması. Gerçek hali adapters/answers.py dosyasında."""

import uuid
from typing import Protocol

from chat_service.domain.completion import AnswerDone, AnswerFailed


class StorageUnavailableError(Exception):
    """Veritabanına ulaşılamadı. Aynı yazma biraz sonra yeniden denenebilir."""


class AnswerRepository(Protocol):
    """Her yazma yalnızca cevap hâlâ açıkken (pending ya da streaming) geçerlidir.

    Üretici ve bekçi görev aynı anda yazarsa ilk davranan kazanır. Hepsi
    StorageUnavailableError verebilir.
    """

    async def start_streaming(self, answer_id: uuid.UUID) -> None:
        """İlk metin geldi."""
        ...

    async def complete(self, answer_id: uuid.UUID, result: AnswerDone, text: str) -> bool:
        """Son durumu, metni ve message.completed olayını birlikte yazar.

        Cevabı daha önce başkası kapattıysa hiçbir şey yazmaz ve False döner.
        """
        ...

    async def fail(self, answer_id: uuid.UUID, result: AnswerFailed) -> bool:
        """Cevabı failed yapar ve message.failed olayını yazar. Dönüşü complete gibidir."""
        ...
