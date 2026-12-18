"""İstek kayıtlarını okuma. Gerçek hali adapters/usage_requests.py'de (PostgreSQL)."""

from collections.abc import Sequence
from typing import Protocol

from usage_service.domain.usage_request import ListPosition, RequestFilter, UsageRequest


class UsageRequests(Protocol):
    async def latest(
        self, chosen: RequestFilter, *, after: ListPosition | None, limit: int
    ) -> Sequence[UsageRequest]:
        """Süzgeçlere uyan kayıtlar, en yeniden eskiye. after verilirse ondan sonrakiler."""
        ...
