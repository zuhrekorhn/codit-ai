"""Uzayan sohbetin eski bölümünü cevap başladıktan sonra arka planda özetler (ADR 0020).

İş API sürecinde çalışır, çünkü mesajları açan anahtar chat-worker'da yoktur.
"""

import asyncio
import logging
import uuid
from collections.abc import Coroutine, Sequence
from datetime import datetime
from typing import Any

from chat_service.domain.history import Turn
from chat_service.domain.owner import Owner
from chat_service.domain.summary import (
    Section,
    SummarySection,
    is_full,
    may_need_summary,
    sections_to_summarize,
)
from chat_service.ports.conversation_summaries import ConversationSummaries
from chat_service.ports.credits import Credits
from chat_service.ports.summarizer import Summarizer, SummaryDisabledError, SummaryUnavailableError

logger = logging.getLogger(__name__)

# Bu sürecin aynı anda isteyeceği özet. Fazlası sırasını bekler.
MAX_CALLS = 4
# Yarım kalan bölümler sonraki mesajda çıkar. Sohbetin ayrıldığı süreden (CLAIM_SECONDS) kısadır.
RUN_SECONDS = 240.0
SHUTDOWN_SECONDS = 5.0


class PrepareSummaries:
    def __init__(
        self, summaries: ConversationSummaries, summarizer: Summarizer, credits_: Credits
    ) -> None:
        self._summaries = summaries
        self._summarizer = summarizer
        self._credits = credits_
        self._calls = asyncio.Semaphore(MAX_CALLS)
        self._tasks: set[asyncio.Task[None]] = set()

    def start(
        self, owner: Owner, conversation_id: uuid.UUID, turns: Sequence[Turn], model_id: uuid.UUID
    ) -> None:
        """Beklemeden döner. turns son soruyu içermez, yani hiçbiri artık değişmez."""
        if not may_need_summary(turns):
            return
        self._start(self._run(owner, conversation_id, turns, model_id))

    def start_claimed(
        self,
        conversation_id: uuid.UUID,
        claim: datetime,
        turns: Sequence[Turn],
        model_id: uuid.UUID,
        *,
        at_least: int,
    ) -> None:
        """Yeri önceden ayrılmış işi başlatır. Kullanıcı "Topla" deyince çağrılır."""
        self._start(self._work(conversation_id, claim, turns, model_id, at_least))

    def _start(self, work: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def shutdown(self) -> None:
        """Süren özetleri keser. Bitmiş olanlar kaydedilir."""
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.wait(self._tasks, timeout=SHUTDOWN_SECONDS)

    async def wait(self) -> None:
        """Süren işlerin bitmesini bekler (testler)."""
        await asyncio.gather(*self._tasks)

    async def _run(
        self, owner: Owner, conversation_id: uuid.UUID, turns: Sequence[Turn], model_id: uuid.UUID
    ) -> None:
        try:
            sections = await self._summaries.sections(conversation_id)
            if not sections_to_summarize(turns, sections):
                return
            # Özetin tutarı da günlük sınıra sayılır.
            if await self._credits.is_day_full(owner):
                return
            claim = await self._summaries.claim(conversation_id, use_now=is_full(turns, sections))
        except Exception:
            _log_failure(conversation_id)
            return
        if claim is not None:
            await self._work(conversation_id, claim, turns, model_id)

    async def _work(
        self,
        conversation_id: uuid.UUID,
        claim: datetime,
        turns: Sequence[Turn],
        model_id: uuid.UUID,
        at_least: int | None = None,
    ) -> None:
        done: list[SummarySection] = []
        try:
            try:
                # Yer ayrılana kadar başka bir kopya aynı bölümleri yazmış olabilir.
                missing = await self._missing(conversation_id, turns, at_least)
                done = await self._summarize(missing, model_id)
            finally:
                await self._summaries.finish(conversation_id, claim, done)
        except Exception:
            _log_failure(conversation_id)

    async def _missing(
        self, conversation_id: uuid.UUID, turns: Sequence[Turn], at_least: int | None = None
    ) -> list[Section]:
        sections = await self._summaries.sections(conversation_id)
        return sections_to_summarize(turns, sections, at_least=at_least)

    async def _summarize(
        self, sections: Sequence[Section], model_id: uuid.UUID
    ) -> list[SummarySection]:
        """Baştan başlayıp aralıksız çıkan özetler. Birinin yeri boş kalırsa sonrakiler atılır."""
        tasks = [asyncio.create_task(self._ask(section, model_id)) for section in sections]
        try:
            if tasks:
                await asyncio.wait(tasks, timeout=RUN_SECONDS)
        except asyncio.CancelledError:
            # Kapanış. Parası ödenmiş özetler yine de kaydedilir, görev ondan sonra biter.
            pass
        finally:
            for task in tasks:
                task.cancel()
        done: list[SummarySection] = []
        for task in tasks:
            summary = task.result() if task.done() and not task.cancelled() else None
            if summary is None:
                break
            done.append(summary)
        return done

    async def _ask(self, section: Section, model_id: uuid.UUID) -> SummarySection | None:
        """Çıkmayan özet bir kez daha istenir, yoksa sonraki bölümlerin parası boşa giderdi."""
        for _ in range(2):
            try:
                async with self._calls:
                    text = await self._summarizer.summarize(model_id, section.messages)
            except SummaryDisabledError:
                return None
            except SummaryUnavailableError as error:
                logger.warning("summary.unavailable", extra={"reason": str(error)})
            else:
                return SummarySection(section.from_seq, section.to_seq, text, is_active=False)
        return None


def _log_failure(conversation_id: uuid.UUID) -> None:
    """Arka plandaki görevin hatasını kimse görmez. Sohbet özetsiz sürer."""
    logger.exception("summary.unexpected_error", extra={"conversation_id": str(conversation_id)})
