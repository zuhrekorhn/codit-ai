"""Sohbetin doluluğunu ve özetini gösterir, "Topla" deyince beklemeden özetletir (ADR 0020)."""

import uuid

from chat_service.application.prepare_summaries import PrepareSummaries
from chat_service.application.read_messages import ReadMessages
from chat_service.domain.context import ContextView, view_context
from chat_service.domain.conversation import ConversationNotFoundError
from chat_service.domain.owner import Owner
from chat_service.domain.summary import sections_to_summarize
from chat_service.ports.answer_limit import AnswerLimit
from chat_service.ports.conversation_summaries import ConversationSummaries
from chat_service.ports.conversations import ConversationRepository
from chat_service.ports.credits import Credits
from chat_service.ports.summarizer import SummaryUnavailableError


class NothingToSummarizeError(Exception):
    """Son mesajlardan önce bir bölümü dolduracak kadar mesaj yok."""


class NoSummaryError(Exception):
    """Bu sohbette kullanılan bir özet yok."""


class ConversationContext:
    def __init__(
        self,
        conversations: ConversationRepository,
        read: ReadMessages,
        summaries: ConversationSummaries,
        preparing: PrepareSummaries,
        credits_: Credits,
        limit: AnswerLimit,
        *,
        enabled: bool,
    ) -> None:
        self._conversations = conversations
        self._read = read
        self._summaries = summaries
        self._preparing = preparing
        self._credits = credits_
        self._limit = limit
        self.enabled = enabled

    async def view(self, owner: Owner, conversation_id: uuid.UUID) -> ContextView:
        """Sohbet yoksa ConversationNotFoundError verir."""
        stored = await self._summaries.context(owner, conversation_id)
        if stored is None:
            raise ConversationNotFoundError
        return view_context(stored)

    async def text(self, owner: Owner, conversation_id: uuid.UUID) -> str:
        """Modele giden özetler. Aynen giden uzun metinler sohbette durduğu için yazılmaz."""
        if not self.enabled:
            raise NoSummaryError
        if await self._summaries.context(owner, conversation_id) is None:
            raise ConversationNotFoundError
        sections = await self._summaries.sections(conversation_id)
        texts = [section.text for section in sections if section.is_active]
        if not texts:
            raise NoSummaryError
        return "\n\n---\n\n".join(texts)

    async def summarize(self, owner: Owner, conversation_id: uuid.UUID) -> None:
        """Beklemeden döner. Hazır özetler hemen kullanılır, kalan bölümler arka planda çıkar.

        Özetlenecek bir şey yoksa NothingToSummarizeError, sık istenirse AnswerLimitError verir.
        Günlük harcama sınırı doluysa SummaryUnavailableError verir.
        """
        if not self.enabled:
            raise NothingToSummarizeError
        state = await self._conversations.load(owner, conversation_id)
        sections = await self._summaries.sections(conversation_id)
        is_ready = any(not section.is_active for section in sections)
        missing = sections_to_summarize(state.turns, sections, at_least=0)
        if not is_ready and not missing:
            raise NothingToSummarizeError
        await self._limit.check(owner.person_id)
        if is_ready:
            await self._summaries.activate(conversation_id, sections[-1].to_seq)
        if not missing:
            return
        if await self._credits.is_day_full(owner):
            if is_ready:
                return
            raise SummaryUnavailableError("day_full")
        model_id = (await self._read.one(owner, state.latest_answer_id)).model_id
        if model_id is None:
            raise RuntimeError("Cevabın modeli yazılmamış")
        # Yer burada ayrılır ki arayüz bir sonraki sorusunda özetlendiğini görsün.
        claim = await self._summaries.claim(conversation_id, use_now=True)
        if claim is not None:
            self._preparing.start_claimed(conversation_id, claim, state.turns, model_id, at_least=0)
