"""Modele gidecek geçmişi, varsa eski bölümün özetiyle birlikte hazırlar (ADR 0020)."""

import uuid
from collections.abc import Sequence

from chat_service.application.prepare_summaries import PrepareSummaries
from chat_service.domain.content import Content
from chat_service.domain.history import AttachedImage, Turn
from chat_service.domain.owner import Guest, Owner
from chat_service.domain.summary import Prompt, build_prompt
from chat_service.ports.conversation_summaries import ConversationSummaries


class SummarizedHistory:
    def __init__(
        self, summaries: ConversationSummaries, preparing: PrepareSummaries, *, enabled: bool
    ) -> None:
        self._summaries = summaries
        self._preparing = preparing
        self._enabled = enabled

    async def prompt(
        self,
        owner: Owner,
        conversation_id: uuid.UUID,
        turns: Sequence[Turn],
        question: Content,
        attached: tuple[AttachedImage, ...] = (),
    ) -> Prompt:
        """Kapalıyken hazır özetler de kullanılmaz, sohbetin tamamı gider."""
        if not self._enabled or isinstance(owner, Guest):
            return build_prompt(turns, question, (), attached)
        sections = await self._summaries.sections(conversation_id)
        return build_prompt(turns, question, sections, attached)

    async def mark_used(self, conversation_id: uuid.UUID, prompt: Prompt) -> None:
        if prompt.activates_to is not None:
            await self._summaries.activate(conversation_id, prompt.activates_to)

    def prepare(
        self, owner: Owner, conversation_id: uuid.UUID, turns: Sequence[Turn], model_id: uuid.UUID
    ) -> None:
        """Sohbet uzadıysa eski bölümü arka planda özetletir. Beklemeden döner."""
        if self._enabled and not isinstance(owner, Guest):
            self._preparing.start(owner, conversation_id, turns, model_id)
