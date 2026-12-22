"""Bir kullanıcının ne sıklıkta arama yapabileceği. Gerçek hali adapters/search_limit.py'de."""

import uuid
from typing import Protocol


class SearchLimitError(Exception):
    """Kullanıcı sınırını doldurdu. retry_after kaç saniye beklemesi gerektiğidir."""

    def __init__(self, retry_after: int) -> None:
        super().__init__()
        self.retry_after = retry_after


class SearchLimit(Protocol):
    async def check(self, person_id: uuid.UUID) -> None:
        """Bir aramayı sayar. Sınır dolduysa SearchLimitError verir."""
        ...
