"""Kullanıcının sohbetlerini listeleme, okuma, değiştirme ve silme."""

import uuid
from contextlib import aclosing
from dataclasses import dataclass
from datetime import timedelta

from chat_service.domain.conversation import (
    Conversation,
    ConversationChange,
    ListPosition,
)
from chat_service.domain.owner import Member, Owner
from chat_service.domain.title_search import has_words, words_of
from chat_service.ports.model_service import ModelService
from chat_service.ports.saved_conversations import SavedConversations
from chat_service.ports.search_limit import SearchLimit

# Silinen sohbet bu süre boyunca geri getirilebilir, sonra kalıcı olarak silinir. Öneri,
# KVKK danışmanıyla netleşecek (services/chat/SCHEMA.md, "Silme").
DELETED_KEPT_FOR = timedelta(days=30)

# Aramada dönen en çok sohbet ve bakılan en çok başlık.
MAX_FOUND = 50
MAX_SCANNED = 5_000


@dataclass(frozen=True)
class ConversationPage:
    items: list[Conversation]
    # Sonraki sayfa bu sohbetin ardından başlar. None: liste bitti.
    next_after: ListPosition | None


@dataclass(frozen=True)
class SearchResult:
    items: list[Conversation]
    # Dönenlerden başka eşleşen sohbet ya da bakılmamış başlık kaldı.
    has_more: bool


class ManageConversations:
    """Sohbet bulunamazsa metotlar ConversationNotFoundError verir."""

    def __init__(
        self, saved: SavedConversations, model: ModelService, searches: SearchLimit
    ) -> None:
        self._saved = saved
        self._model = model
        self._searches = searches

    async def page(
        self, owner: Owner, *, after: ListPosition | None, limit: int
    ) -> ConversationPage:
        """Çalışma alanının sohbetleri, en son konuşulan üstte."""
        # Bir sohbet fazla istenir, böylece başka sayfa olup olmadığı anlaşılır.
        found = await self._saved.latest(owner, after=after, limit=limit + 1)
        shown = found[:limit]
        return ConversationPage(shown, shown[-1].position if len(found) > limit else None)

    async def search(self, owner: Member, query: str) -> SearchResult:
        """Başlığında aranan bütün kelimeler geçen sohbetler, en son konuşulan üstte.

        Kullanıcı arama sınırını doldurduysa SearchLimitError verir.
        """
        words = words_of(query)
        if not words:
            return SearchResult([], has_more=False)
        await self._searches.check(owner.person_id)
        found: list[Conversation] = []
        scanned = 0
        async with aclosing(self._saved.scan(owner, limit=MAX_SCANNED + 1)) as conversations:
            async for conversation in conversations:
                scanned += 1
                is_match = has_words(conversation.title, words)
                if scanned > MAX_SCANNED or (is_match and len(found) == MAX_FOUND):
                    return SearchResult(found, has_more=True)
                if is_match:
                    found.append(conversation)
        return SearchResult(found, has_more=False)

    async def one(self, owner: Owner, conversation_id: uuid.UUID) -> Conversation:
        return await self._saved.get(owner, conversation_id)

    async def change(
        self, owner: Owner, conversation_id: uuid.UUID, change: ConversationChange
    ) -> Conversation:
        """Başlığı ya da model seçimini değiştirir. Seçim sonraki mesajdan itibaren geçerlidir."""
        return await self._saved.update(owner, conversation_id, change)

    async def delete(self, owner: Owner, conversation_id: uuid.UUID) -> None:
        """Sohbeti siler ve akan cevabını durdurur. Tekrar çağrılırsa bir şey yapmaz."""
        answer_id = await self._saved.delete(owner, conversation_id, DELETED_KEPT_FOR)
        if answer_id is not None:
            await self._model.cancel(answer_id)
