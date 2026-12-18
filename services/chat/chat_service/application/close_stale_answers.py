"""Bekçi görev: üreticisi çökmüş cevapları kapatır (services/chat/SCHEMA.md, Yarıda kalan cevap)."""

import asyncio
import logging
import uuid
from datetime import timedelta

from chat_service.application.send_message import ANSWER_DEADLINE
from chat_service.domain.completion import AnswerFailed, AnswerSpending
from chat_service.ports.answers import StaleAnswers, StorageUnavailableError
from chat_service.ports.model_service import AnswerSpendings

logger = logging.getLogger(__name__)

# Üretici süre sınırından sonra kendi kaydını yazabilsin diye 2 dakika pay bırakılır.
STALE_AFTER = ANSWER_DEADLINE + timedelta(minutes=2)
# Harcama model'e bir kez ve en çok bu kadar sorulur. Bir turda birçok cevap kapatılabilir.
ASK_SECONDS = 2.0


class CloseStaleAnswers:
    def __init__(
        self, answers: StaleAnswers, spendings: AnswerSpendings, *, ask_seconds: float = ASK_SECONDS
    ) -> None:
        self._answers = answers
        self._spendings = spendings
        self._ask_seconds = ask_seconds

    async def __call__(self) -> int:
        """Süresi geçmiş açık cevapları interrupted yapar, kaçını kapattığını döner."""
        closed = 0
        for answer in await self._answers.find_stale(STALE_AFTER):
            context = {"message_id": str(answer.id)}
            result = AnswerFailed.without_usage(answer.model_id, "interrupted")
            spending = await self._spending(answer.id)
            if spending is not None:
                result = result.with_spending(spending)
            try:
                # False: cevap arada bitti ya da onu başka bir kopya kapattı.
                if await self._answers.fail(answer.id, result):
                    closed += 1
                    logger.warning("answer.closed_by_watchdog", extra=context)
            except StorageUnavailableError:
                raise
            except Exception:
                # Kapatılamayan tek bir cevap diğerlerini bekletmesin.
                logger.exception("answer.not_closed", extra=context)
        return closed

    async def _spending(self, answer_id: uuid.UUID) -> AnswerSpending | None:
        """Öğrenilemezse None. Hata cevabı kapatmayı durdurmaz, kullanıcı hâlâ bekliyordur.

        model süre sınırını çoktan geçti. Kayıt hâlâ running ise o da çökmüştür, beklenmez.
        """
        try:
            async with asyncio.timeout(self._ask_seconds):
                spending = await self._spendings.spending(answer_id)
        except Exception as error:
            reason = type(error).__name__
        else:
            if spending is not None:
                return spending
            reason = "not_recorded"
        logger.warning(
            "answer.spending_unknown", extra={"message_id": str(answer_id), "reason": reason}
        )
        return None
