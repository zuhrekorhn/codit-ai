"""model'e sorulan görsel isteği kontrolü. Ağ MockTransport ile taklit edilir."""

import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from codit_platform.http_client import ServiceClient

from chat_service.adapters.image_requests import HttpImageRequests
from chat_service.domain.content import TextPart
from chat_service.domain.history import HistoryMessage

pytestmark = pytest.mark.anyio
Handler = Callable[[httpx2.Request], httpx2.Response]


async def _drawing(handler: Handler, count: int = 1) -> str | None:
    messages = [
        HistoryMessage("user" if index % 2 == 0 else "assistant", (TextPart(str(index)),))
        for index in range(count)
    ]
    transport = httpx2.MockTransport(handler)
    async with ServiceClient("model", "http://model", transport=transport) as client:
        return await HttpImageRequests(client).drawing(messages)


@pytest.mark.parametrize("drawing", ["Kedi", None])
async def test_kararin_tarifi_doner(drawing: str | None) -> None:
    assert await _drawing(lambda _: httpx2.Response(200, json={"drawing": drawing})) == drawing


async def test_uzun_sohbetin_son_mesajlari_gider() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/internal/completions/route"
        sent.extend(json.loads(request.content)["messages"])
        return httpx2.Response(200, json={"drawing": None})

    await _drawing(handler, count=21)

    assert [message["content"][0]["text"] for message in sent] == [str(n) for n in range(12, 21)]
    assert sent[0]["role"] == "user"


@pytest.mark.parametrize("status", [200, 404, 500, 503])
async def test_cevap_alinamazsa_gorsel_istenmiyor_sayilir(status: int) -> None:
    calls = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        return httpx2.Response(status, json={"baska": 1})

    assert await _drawing(handler) is None
    # Tekrar denenmez, kullanıcı bekliyor.
    assert len(calls) == 1


async def test_model_e_ulasilamazsa_gorsel_istenmiyor_sayilir() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("süre doldu", request=request)

    assert await _drawing(handler) is None
