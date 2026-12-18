"""Kullanım senaryosu: istek kayıtlarının bir sayfası."""

from usage_service.domain.usage_request import ListPosition, RequestFilter, RequestPage
from usage_service.ports.usage_requests import UsageRequests


class ListRequests:
    def __init__(self, requests: UsageRequests) -> None:
        self._requests = requests

    async def __call__(
        self, chosen: RequestFilter, *, after: ListPosition | None, limit: int
    ) -> RequestPage:
        # Bir kayıt fazla istenir, böylece başka sayfa olup olmadığı anlaşılır.
        found = await self._requests.latest(chosen, after=after, limit=limit + 1)
        shown = found[:limit]
        return RequestPage(shown, shown[-1].position if len(found) > limit else None)
