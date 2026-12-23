"""model servisine giden çağrılar. Gerçek hali adapters/model_service.py dosyasında."""

import uuid
from collections.abc import AsyncGenerator, Sequence
from typing import Protocol

from chat_service.domain.completion import (
    AnswerPart,
    AnswerSpending,
    CompletionRequest,
    Estimate,
)
from chat_service.domain.conversation import ModelPreference
from chat_service.domain.history import HistoryMessage
from chat_service.domain.route import NO_GUESS, TaskGuess


class SpendingUnavailableError(Exception):
    """model'e ulaşılamadı ya da cevabı okunamadı. Yeniden sorulabilir."""


class AnswerSpendings(Protocol):
    """model'in harcama kaydı. Bekçi görev model'in yalnızca bu kısmını görür."""

    async def spending(self, answer_id: uuid.UUID) -> AnswerSpending | None:
        """Son olayı alınamayan cevabın harcaması. Kayıt yoksa None, harcama bilinmiyordur.

        SpendingUnavailableError verebilir. Kendisi tekrar denemez.
        """
        ...


class ModelService(AnswerSpendings, Protocol):
    async def estimate(
        self,
        answer_id: uuid.UUID,
        preference: ModelPreference | None,
        messages: Sequence[HistoryMessage],
        *,
        max_output_tokens: int | None = None,
        max_cost: int | None = None,
        task: TaskGuess = NO_GUESS,
        summary: str | None = None,
        earlier_task_types: Sequence[str | None] = (),
        ignore_task_rules: bool = False,
    ) -> Estimate:
        """Modeli seçtirir ve en yüksek maliyeti öğrenir. preference None ise misafirin cevabıdır,
        modeli ücretsiz denemenin kuralı seçer. Misafirin cevabında web araması hep istenir.

        max_output_tokens verilirse cevap ondan uzun olmaz. max_cost (USD mikro-cent) verilirse
        cevap, maliyeti bu tutarı aşmayacak kadar kısaltılır.

        task sorunun görev türüdür, seçimle birlikte kaydedilir. summary, messages'tan önceki
        bölümün özetidir ve maliyete girer.

        earlier_task_types sohbetteki önceki soruların türleridir, eskiden yeniye. model bunlara
        bakarak sohbette aynı modeli kullanır. ignore_task_rules true ise genel kural kullanılır.

        ModelNotAvailableError, ModelCannotSeeImagesError, ContextTooLongError ya da
        CostLimitTooLowError verebilir.
        """
        ...

    def complete(self, request: CompletionRequest) -> AsyncGenerator[AnswerPart]:
        """Cevabı akıtır. Son eleman her zaman AnswerDone ya da AnswerFailed'dir."""
        ...

    async def cancel(self, answer_id: uuid.UUID) -> None:
        """Akan cevabı durdurmasını ister. Cevabı complete'teki akış cancelled olarak bitirir.

        İletilemezse hata vermez, log'a yazar. Cevap o zaman sonuna kadar üretilir.
        """
        ...
