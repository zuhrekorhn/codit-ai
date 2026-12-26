"""Biten cevabın düşünmesini saymak (#412). Ortalama katalogla birlikte okunur."""

import asyncio
import logging
import uuid

from model_service.domain.selection import ReasoningEffort
from model_service.domain.usage import TokenUsage
from model_service.ports.thinking_counts import ThinkingCounts, ThinkingCountsUnavailableError

logger = logging.getLogger(__name__)

# Veritabanı takılırsa kayıt görevleri birikmesin diye yazma bu kadar saniyede bırakılır.
WRITE_SECONDS = 5.0


class ThinkingRecords:
    """Her cevabı ayrı bir görev yazar, cevap onu beklemez. Yazılamayan sayı kaybolur.

    Kaybolan birkaç sayı ortalamayı değiştirmez, bu yüzden yeniden denenmez.
    """

    def __init__(self, counts: ThinkingCounts) -> None:
        self._counts = counts
        # asyncio görevleri zayıf tutar. Burada durmayan görev bitmeden silinebilirdi.
        self._writing: set[asyncio.Task[None]] = set()

    def add(self, model_id: uuid.UUID, effort: ReasoningEffort | None, usage: TokenUsage) -> None:
        """Düşünme sayısı bilinmiyorsa ya da modelin düşünmesi kapalıysa bir şey yazmaz."""
        if usage.reasoning_tokens is None or effort in (None, "none"):
            return
        task = asyncio.create_task(self._write(model_id, effort, usage.reasoning_tokens))
        self._writing.add(task)
        task.add_done_callback(self._writing.discard)

    async def close(self, seconds: float) -> None:
        if not self._writing:
            return
        _, late = await asyncio.wait(self._writing, timeout=seconds)
        if late:
            logger.error("thinking.not_finished", extra={"count": len(late)})

    async def _write(self, model_id: uuid.UUID, effort: ReasoningEffort, tokens: int) -> None:
        try:
            async with asyncio.timeout(WRITE_SECONDS):
                await self._counts.add(model_id, effort, tokens)
        except (ThinkingCountsUnavailableError, TimeoutError) as error:
            logger.error(
                "thinking.not_saved",
                extra={"model_id": str(model_id), "error": str(error) or type(error).__name__},
            )
