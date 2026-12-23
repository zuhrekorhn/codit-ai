"""model'in özetleme ucunun istemcisi, taklit HTTP ile."""

import json
import uuid
from collections.abc import Callable

import httpx2
import pytest
from codit_platform.http_client import ServiceClient

from chat_service.adapters.summarizer import HttpSummarizer
from chat_service.domain.content import TextPart
from chat_service.domain.history import HistoryMessage
from chat_service.ports.summarizer import SummaryUnavailableError

pytestmark = pytest.mark.anyio
MODEL = uuid.uuid4()
MESSAGES = [HistoryMessage("user", (TextPart("Merhaba"),))]


def _summarizer(handler: Callable[[httpx2.Request], httpx2.Response]) -> HttpSummarizer:
    transport = httpx2.MockTransport(handler)
    return HttpSummarizer(ServiceClient("model", "http://model.test", transport=transport))


async def test_istek_sozlesmedeki_gibi_gider() -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(200, json={"summary": "Özet"})

    assert await _summarizer(handler).summarize(MODEL, MESSAGES) == "Özet"

    assert requests[0].url.path == "/internal/completions/summarize"
    assert json.loads(requests[0].content) == {
        "model_id": str(MODEL),
        "messages": [{"role": "user", "content": [{"type": "text", "text": "Merhaba"}]}],
    }


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (httpx2.Response(200, json={"summary": None}), "disabled"),
        (httpx2.Response(422, json={"code": "validation_failed"}), "422"),
        (httpx2.Response(503), "ServiceUnavailableError"),
        (httpx2.Response(200, json={"summary": 3}), "ValidationError"),
    ],
    ids=["kapalı", "red", "çıkmadı", "bozuk"],
)
async def test_cikmayan_ozet_tekrar_denenmez(response: httpx2.Response, reason: str) -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return response

    with pytest.raises(SummaryUnavailableError, match=reason):
        await _summarizer(handler).summarize(MODEL, MESSAGES)

    assert len(requests) == 1
