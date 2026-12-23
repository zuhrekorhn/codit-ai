"""Modele gidecek geçmişi, varsa eski bölümün özetiyle birlikte hazırlar (ADR 0020)."""

import uuid
from collections.abc import Sequence

from chat_service.domain.content import Content
from chat_service.domain.history import Turn
from chat_service.domain.owner import Guest, Owner
from chat_service.domain.summary import Prompt, build_prompt
from chat_service.ports.conversation_summaries import ConversationSummaries


class SummarizedHistory:
    def __init__(self, summaries: ConversationSummaries, *, enabled: bool) -> None:
        self._summaries = summaries
        self._enabled = enabled

    async def prompt(
        self, owner: Owner, conversation_id: uuid.UUID, turns: Sequence[Turn], question: Content
    ) -> Prompt:
        """Kapalıyken hazır özetler de kullanılmaz, sohbetin tamamı gider."""
        if not self._enabled or isinstance(owner, Guest):
            return build_prompt(turns, question, ())
        return build_prompt(turns, question, await self._summaries.sections(conversation_id))

    async def mark_used(self, conversation_id: uuid.UUID, prompt: Prompt) -> None:
        if prompt.activates_to is not None:
            await self._summaries.activate(conversation_id, prompt.activates_to)
