"""Cevap kapanırken öğrenilemeyen harcamayı sonradan öğrenir (SCHEMA.md, Geç öğrenilen harcama)."""

import logging

from chat_service.application.send_message import ANSWER_DEADLINE
from chat_service.ports.late_spendings import LateSpendings, WaitingSpending
from chat_service.ports.model_service import AnswerSpendings, SpendingUnavailableError

logger = logging.getLogger(__name__)


class LearnLateSpendings:
    def __init__(self, waiting: LateSpendings, spendings: AnswerSpendings) -> None:
        self._waiting = waiting
        self._spendings = spendings

    async def __call__(self) -> int:
        """Bekleyen olayların harcamasını model'e bir kez sorar, kaçını öğrendiğini döner."""
        learned = 0
        for event in await self._waiting.find_waiting():
            context = {"message_id": str(event.answer_id)}
            try:
                if await self._learn(event):
                    learned += 1
                    logger.info("answer.spending_learned", extra=context)
            except SpendingUnavailableError:
                # model hâlâ kapalı olabilir. Olay bekler, sonraki turda yeniden sorulur.
                continue
            except Exception:
                # Tek bir bozuk kayıt diğerlerini bekletmesin.
                logger.exception("answer.spending_not_learned", extra=context)
        return learned

    async def _learn(self, event: WaitingSpending) -> bool:
        spending = await self._spendings.spending(event.answer_id)
        # model'in süre sınırı geçtiyse cevap artık sürmüyordur, model ortasında çökmüştür.
        if spending is not None and spending.running and event.age < ANSWER_DEADLINE:
            return False
        # Kayıt yoksa sonradan da gelmez, olay "bilinmiyor" olarak bırakılır.
        released = await self._waiting.release(event.event_id, spending)
        return released and spending is not None
