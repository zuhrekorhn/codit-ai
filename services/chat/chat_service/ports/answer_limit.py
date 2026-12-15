"""Bir kullanıcının ne sıklıkta cevap isteyebileceği. Gerçek hali adapters/answer_limit.py'de."""

import uuid
from typing import Protocol


class AnswerLimitError(Exception):
    """Kullanıcı sınırını doldurdu. retry_after kaç saniye beklemesi gerektiğidir."""

    def __init__(self, retry_after: int) -> None:
        super().__init__()
        self.retry_after = retry_after


class AnswerLimit(Protocol):
    async def check(self, person_id: uuid.UUID) -> None:
        """Bir cevap isteğini sayar. Sınır dolduysa AnswerLimitError verir."""
        ...
