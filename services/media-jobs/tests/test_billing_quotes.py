"""billing'in kredi çevirisi ucunu çağıran istemci. billing sahtedir."""

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest
from codit_platform.http_client import ServiceClient

from media_jobs_service.adapters.billing_quotes import BillingQuotes
from media_jobs_service.ports.unavailable import UnavailableError

pytestmark = pytest.mark.anyio


class Billing:
    def __init__(self) -> None:
        self.answer: tuple[int, Any] = (200, {"estimated_millicredits": 39_000})
        self.requests: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append((request.url.path, json.loads(request.content)))
        status, body = self.answer
        return httpx2.Response(status, json=body)


@pytest.fixture
def billing() -> Billing:
    return Billing()


@pytest.fixture
async def quotes(billing: Billing) -> AsyncIterator[BillingQuotes]:
    transport = httpx2.MockTransport(billing)
    async with ServiceClient(
        "billing", "http://billing", transport=transport, retry_base_delay=0
    ) as client:
        yield BillingQuotes(client)


async def test_tutarin_kredi_karsiligi_doner(quotes: BillingQuotes, billing: Billing) -> None:
    assert await quotes.to_millicredits(3_900_000) == 39_000
    assert billing.requests == [("/internal/quotes", {"estimated_cost": 3_900_000})]


@pytest.mark.parametrize(
    "answer",
    [
        (403, {"code": "forbidden"}),
        (200, {"estimated_millicredits": "39000"}),
        (200, {"estimated_millicredits": -1}),
        (200, {}),
    ],
)
async def test_ret_ve_bozuk_cevap_hata_loguyla_cevapsiz_sayilir(
    quotes: BillingQuotes,
    billing: Billing,
    answer: tuple[int, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    billing.answer = answer

    with caplog.at_level(logging.ERROR), pytest.raises(UnavailableError):
        await quotes.to_millicredits(100)

    assert caplog.records


async def test_billing_kapaliysa_cevapsiz_sayilir(quotes: BillingQuotes, billing: Billing) -> None:
    billing.answer = (503, {"code": "service_unavailable"})

    with pytest.raises(UnavailableError):
        await quotes.to_millicredits(100)
