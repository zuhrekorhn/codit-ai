"""Kullanım senaryosu: kullanıcının mesajlarının içinde arama (#800).

Mesajlar şifreli olduğu için veritabanı arayamaz. Yeni sohbetten eskiye doğru küçük gruplar
halinde çözülüp bakılır. Grupların arasında servis başka işlere, ör. akan cevaplara döner.
"""

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable, Iterator, Sequence
from dataclasses import dataclass

from chat_service.domain.content import is_blank
from chat_service.domain.history import Role
from chat_service.domain.message_search import SnippetPart, searched_text, snippet
from chat_service.domain.owner import Member
from chat_service.domain.title_search import has_words, words_of
from chat_service.ports.message_search import SearchableMessages, SearchCandidate
from chat_service.ports.search_limit import SearchLimit, SearchLimitError

MAX_FOUND = 20
MAX_CONVERSATIONS = 5_000
MAX_MESSAGES = 10_000
MAX_SECONDS = 2.0
# Tek seferde kaç sohbetin mesaj listesi okunur.
CONVERSATION_BATCH = 50
# Tek seferde çözülen metin. Bir mesaj bundan uzunsa tek başına okunur.
GROUP_BYTES = 256_000
GROUP_MESSAGES = 200
# Bir kopyada aynı anda çalışan arama ve sırada en çok bekleme.
MAX_RUNNING = 2
MAX_WAIT_SECONDS = 3.0


@dataclass(frozen=True)
class FoundMessage:
    conversation_id: uuid.UUID
    title: str
    message_id: uuid.UUID
    seq: int
    role: Role
    snippet: tuple[SnippetPart, ...]


@dataclass(frozen=True)
class MessageSearchResult:
    items: list[FoundMessage]
    # Eşleşen başka sohbet var, en fazla MAX_FOUND tanesi döner.
    has_more: bool = False
    # Süre ya da sayı sınırı doldu, daha eski mesajlara bakılmadı.
    is_partial: bool = False


class SearchMessages:
    def __init__(
        self,
        stored: SearchableMessages,
        searches: SearchLimit,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._stored = stored
        self._searches = searches
        self._clock = clock
        self._running = asyncio.Semaphore(MAX_RUNNING)

    async def __call__(
        self, owner: Member, query: str, is_gone: Callable[[], Awaitable[bool]]
    ) -> MessageSearchResult:
        """Her sohbetten, aranan bütün kelimeleri içeren en yeni mesaj.

        is_gone kullanıcının cevabı beklemekten vazgeçtiğini söyler, arama o zaman durur. Kullanıcı
        sınırını doldurduysa ya da servis başka aramalarla doluysa SearchLimitError verir.
        """
        words = words_of(query)
        if not words:
            return MessageSearchResult([])
        await self._searches.check(owner.person_id)
        try:
            async with asyncio.timeout(MAX_WAIT_SECONDS):
                await self._running.acquire()
        except TimeoutError:
            raise SearchLimitError(retry_after=1) from None
        try:
            scan = _Scan(self._stored, owner, words, self._clock, is_gone)
            await scan.run()
        finally:
            self._running.release()
        return await self._result(owner, scan)

    async def _result(self, owner: Member, scan: "_Scan") -> MessageSearchResult:
        shown = scan.found[:MAX_FOUND]
        titles = await self._stored.titles(owner, [match.conversation_id for match, _ in shown])
        return MessageSearchResult(
            [
                FoundMessage(
                    match.conversation_id,
                    titles[match.conversation_id],
                    match.id,
                    match.seq,
                    match.role,
                    parts,
                )
                for match, parts in shown
                if match.conversation_id in titles
            ],
            has_more=len(scan.found) > MAX_FOUND,
            is_partial=scan.is_partial,
        )


class _Scan:
    """Tek bir arama. found en son konuşulan sohbetten başlar."""

    def __init__(
        self,
        stored: SearchableMessages,
        owner: Member,
        words: tuple[str, ...],
        clock: Callable[[], float],
        is_gone: Callable[[], Awaitable[bool]],
    ) -> None:
        self.found: list[tuple[SearchCandidate, tuple[SnippetPart, ...]]] = []
        self.is_partial = False
        self._stored = stored
        self._owner = owner
        self._words = words
        self._clock = clock
        self._is_gone = is_gone
        self._deadline = clock() + MAX_SECONDS
        self._read = 0
        self._matched: set[uuid.UUID] = set()
        # Güncel cevabına bakılan sıralar. Eski sürümler ekranda görünmez, aranmaz.
        self._answered: set[tuple[uuid.UUID, int]] = set()

    async def run(self) -> None:
        # Bir fazlası istenir, bakılmayan sohbet kalıp kalmadığı böyle anlaşılır.
        ids = await self._stored.conversations(self._owner, MAX_CONVERSATIONS + 1)
        for start in range(0, min(len(ids), MAX_CONVERSATIONS), CONVERSATION_BATCH):
            batch = ids[start : min(start + CONVERSATION_BATCH, MAX_CONVERSATIONS)]
            candidates = await self._stored.candidates(self._owner, batch)
            for group in self._groups(candidates):
                if self._read >= MAX_MESSAGES or self._clock() >= self._deadline:
                    self.is_partial = True
                    return
                await self._look(group)
                if len(self.found) > MAX_FOUND or await self._is_gone():
                    return
        self.is_partial = len(ids) > MAX_CONVERSATIONS

    def _groups(self, candidates: Sequence[SearchCandidate]) -> Iterator[list[SearchCandidate]]:
        group: list[SearchCandidate] = []
        size = 0
        for message in candidates:
            if self._is_done(message):
                continue
            if group and (size + message.size > GROUP_BYTES or len(group) == GROUP_MESSAGES):
                yield group
                group, size = [], 0
                # Az önce bakılan grup bu mesajı gereksiz kılmış olabilir.
                if self._is_done(message):
                    continue
            group.append(message)
            size += message.size
        if group:
            yield group

    def _is_done(self, message: SearchCandidate) -> bool:
        return message.conversation_id in self._matched or (
            message.role == "assistant" and (message.conversation_id, message.seq) in self._answered
        )

    async def _look(self, group: Sequence[SearchCandidate]) -> None:
        self._read += len(group)
        contents = await self._stored.contents(self._owner, [message.id for message in group])
        for message in group:
            content = contents.get(message.id)
            # Metni boş sürüm cevap sayılmaz, bir önceki sürüm günceldir (domain/history.py).
            if content is None or self._is_done(message) or is_blank(content):
                continue
            is_answer = message.role == "assistant"
            if is_answer:
                self._answered.add((message.conversation_id, message.seq))
            text = searched_text(content, is_answer=is_answer)
            if has_words(text, self._words):
                self._matched.add(message.conversation_id)
                self.found.append((message, snippet(text, self._words)))
