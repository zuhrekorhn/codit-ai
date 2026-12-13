"""Bekçi görev: üreticisi çökmüş cevapları kapatır (services/chat/SCHEMA.md, Yarıda kalan cevap)."""

import logging
from datetime import timedelta

from chat_service.application.send_message import ANSWER_DEADLINE
from chat_service.domain.completion import AnswerFailed
from chat_service.ports.answers import StaleAnswers, StorageUnavailableError

logger = logging.getLogger(__name__)

# Üretici süre sınırından sonra kendi kaydını yazabilsin diye 2 dakika pay bırakılır.
STALE_AFTER = ANSWER_DEADLINE + timedelta(minutes=2)


class CloseStaleAnswers:
    def __init__(self, answers: StaleAnswers) -> None:
        self._answers = answers

    async def __call__(self) -> int:
        """Süresi geçmiş açık cevapları interrupted yapar, kaçını kapattığını döner."""
        closed = 0
        for answer in await self._answers.find_stale(STALE_AFTER):
            context = {"message_id": str(answer.id)}
            result = AnswerFailed.without_usage(answer.model_id, "interrupted")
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
