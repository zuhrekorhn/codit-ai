"""Kullanıcı başına arama sınırının Redis'teki hali (ports/search_limit.py)."""

import uuid

from codit_platform.rate_limit import RedisRateLimiter

from chat_service.ports.search_limit import SearchLimitError

WINDOW_SECONDS = 60
# Her arama alanın bütün başlıklarını çözebilir. Arayüz yazarken en çok saniyede birkaç kez arar.
SEARCHES_PER_MINUTE = 120


class RedisSearchLimit:
    def __init__(self, url: str) -> None:
        self._limiter = RedisRateLimiter(
            url, limit=SEARCHES_PER_MINUTE, window_seconds=WINDOW_SECONDS
        )

    async def aclose(self) -> None:
        await self._limiter.aclose()

    async def check(self, person_id: uuid.UUID) -> None:
        wait = await self._limiter.hit(f"chat:searches:{person_id}")
        if wait:
            raise SearchLimitError(retry_after=wait)
