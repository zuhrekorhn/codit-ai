"""Üretilen cevabın durumunun saklanması. Gerçek hali adapters/answers.py dosyasında."""

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol

from chat_service.domain.completion import AnswerDone, AnswerFailed
from chat_service.domain.owner import Owner


class StorageUnavailableError(Exception):
    """Veritabanına ulaşılamadı. Aynı yazma biraz sonra yeniden denenebilir."""


@dataclass(frozen=True)
class StaleAnswer:
    """Süresi geçtiği hâlde hâlâ açık duran cevap."""

    id: uuid.UUID
    model_id: uuid.UUID


class StaleAnswers(Protocol):
    """Bekçi görevin gördüğü kısım. Cevabın metnine ulaşmaz."""

    async def find_stale(self, older_than: timedelta) -> Sequence[StaleAnswer]:
        """En eskiden başlayarak bir turluk cevap. Kalanlar sonraki turda gelir."""
        ...

    async def fail(self, answer_id: uuid.UUID, result: AnswerFailed) -> bool: ...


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

    async def find_cancelled(self, answer_ids: Collection[uuid.UUID]) -> Collection[uuid.UUID]:
        """Verilen cevaplardan durdurulması istenenler."""
        ...


class AnswerCancellations(Protocol):
    async def request_cancel(self, owner: Owner, answer_id: uuid.UUID) -> bool:
        """Durdurma isteğini kaydeder. Cevabın durumuna dokunmaz.

        Cevap açık değilse, yoksa ya da başka bir çalışma alanınınsa False döner.
        """
        ...
