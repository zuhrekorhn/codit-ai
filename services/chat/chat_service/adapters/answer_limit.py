"""Kullanıcı başına cevap sınırının Redis'teki hali (ports/answer_limit.py)."""

import uuid

from codit_platform.rate_limit import RedisRateLimiter

from chat_service.ports.answer_limit import AnswerLimitError

WINDOW_SECONDS = 60


class RedisAnswerLimit:
    def __init__(self, url: str, *, answers_per_minute: int) -> None:
        self._limiter = RedisRateLimiter(
            url, limit=answers_per_minute, window_seconds=WINDOW_SECONDS
        )

    async def aclose(self) -> None:
        await self._limiter.aclose()

    async def check(self, person_id: uuid.UUID) -> None:
        wait = await self._limiter.hit(f"chat:answers:{person_id}")
        if wait:
            raise AnswerLimitError(retry_after=wait)
