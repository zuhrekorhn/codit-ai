"""media-jobs'un görselli sohbet listesi (adapters/media_jobs_conversations.py).

Ağ MockTransport ile taklit edilir.
"""

import uuid
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from codit_platform.http_client import ServiceClient

from chat_service.adapters.media_jobs_conversations import HttpMediaConversations
from chat_service.ports.media_conversations import MediaConversation, MediaJobsUnavailableError

pytestmark = pytest.mark.anyio

BEFORE = datetime(2026, 12, 20, 12, tzinfo=UTC)


def _client(handler: httpx2.MockTransport) -> HttpMediaConversations:
    return HttpMediaConversations(
        ServiceClient("media-jobs", "http://media-jobs", transport=handler, retry_base_delay=0)
    )


async def test_sayfa_istenir_ve_okunur() -> None:
    conversation = MediaConversation(uuid.uuid4(), uuid.uuid4())
    queries: list[dict[str, list[str]]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/internal/conversations"
        queries.append(parse_qs(urlsplit(str(request.url)).query))
        item = {
            "conversation_id": str(conversation.conversation_id),
            "workspace_id": str(conversation.workspace_id),
        }
        return httpx2.Response(200, json={"items": [item], "next_cursor": "c2"})

    page = await _client(httpx2.MockTransport(handler)).page(BEFORE, "c1")

    assert page.items == [conversation]
    assert page.next_cursor == "c2"
    assert queries == [
        {"created_before": ["2026-12-20T12:00:00+00:00"], "limit": ["500"], "cursor": ["c1"]}
    ]


async def test_ilk_sayfada_imlec_gonderilmez() -> None:
    queries: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        queries.append(urlsplit(str(request.url)).query)
        return httpx2.Response(200, json={"items": [], "next_cursor": None})

    page = await _client(httpx2.MockTransport(handler)).page(BEFORE, None)

    assert page.next_cursor is None
    assert "cursor" not in queries[0]


@pytest.mark.parametrize("status", [403, 422, 503])
async def test_basarisiz_cevap_ulasilamaz_sayilir(status: int) -> None:
    transport = httpx2.MockTransport(lambda _: httpx2.Response(status, json={"code": "x"}))

    with pytest.raises(MediaJobsUnavailableError):
        await _client(transport).page(BEFORE, None)
