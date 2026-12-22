"""Worker'ın yürüttüğü soru seti çalıştırmaları. Gerçek hali adapters/eval_queue.py'de."""

import uuid
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Protocol

from model_service.domain.eval_run import AskedQuestion, EvalJob, RunStatus
from model_service.domain.model_try import ModelTry


@dataclass(frozen=True)
class QuestionResult:
    """Bir denemenin sonucu. cost bu denemenin tutarıdır, eski denemelerinki ayrıca durur."""

    attempt: ModelTry
    cost: int
    answer: str | None
    outcome: str | None
    first_text_ms: int | None


class EvalQueue(Protocol):
    async def waiting(self) -> list[uuid.UUID]:
        """Sırada bekleyen, süren ya da cevapsız sorusu kalmış sınavlar, eskiden yeniye."""
        ...

    def claim(self, run_id: uuid.UUID) -> AbstractAsyncContextManager[bool]:
        """Sınavı bu sürece ayırır. Başka bir süreç yürütüyorsa False verir.

        Süreç ölürse sınav kendiliğinden serbest kalır.
        """
        ...

    async def open(self, run_id: uuid.UUID) -> EvalJob:
        """Sınavı okur ve queued ise running yapar.

        Önceki süreçten yarım kalan sorular failed olur, harcamaları olaya yazılır.
        """
        ...

    async def asked(self, run_id: uuid.UUID) -> dict[str, AskedQuestion]: ...

    async def ask(self, run_id: uuid.UUID, question_id: str, worst_cost: int) -> bool:
        """Soruyu istek gitmeden önce en yüksek tutarıyla yazar. Sınav durdurulmuşsa False."""
        ...

    async def answer(
        self, run_id: uuid.UUID, question_id: str, worst_cost: int, result: QuestionResult
    ) -> None:
        """Sonucu ve harcama olayını aynı transaction'da yazar."""
        ...

    async def withdraw(self, run_id: uuid.UUID, question_id: str, worst_cost: int) -> None:
        """İstek hiç gönderilmedi, ask'in yazdığı geri alınır."""
        ...

    async def finish(self, run_id: uuid.UUID, status: RunStatus) -> None:
        """Süren sınavı bitirir. O arada durdurulmuş sınav değişmez."""
        ...
