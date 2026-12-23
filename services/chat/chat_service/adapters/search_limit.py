"""Kullanıcı başına arama sınırının Redis'teki hali (ports/search_limit.py)."""

import uuid

from codit_platform.rate_limit import RedisRateLimiter

from chat_service.ports.search_limit import SearchLimitError

WINDOW_SECONDS = 60
# Her arama alanın bütün başlıklarını çözebilir. Arayüz yazarken en çok saniyede birkaç kez arar.
SEARCHES_PER_MINUTE = 120
# Mesaj araması iki saniye sürebilir. Sayacı ayrıdır, dolunca başlıklarda arama sürer.
MESSAGE_SEARCHES_PER_MINUTE = 30


class RedisSearchLimit:
    def __init__(self, url: str, key: str, limit: int) -> None:
        self._key = key
        self._limiter = RedisRateLimiter(url, limit=limit, window_seconds=WINDOW_SECONDS)

    async def aclose(self) -> None:
        await self._limiter.aclose()

    async def check(self, person_id: uuid.UUID) -> None:
        wait = await self._limiter.hit(f"chat:{self._key}:{person_id}")
        if wait:
            raise SearchLimitError(retry_after=wait)


def title_search_limit(url: str) -> RedisSearchLimit:
    return RedisSearchLimit(url, "searches", SEARCHES_PER_MINUTE)


def message_search_limit(url: str) -> RedisSearchLimit:
    return RedisSearchLimit(url, "message_searches", MESSAGE_SEARCHES_PER_MINUTE)
