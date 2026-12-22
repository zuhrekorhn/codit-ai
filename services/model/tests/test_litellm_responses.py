"""Aramalı cevabın /v1/responses akışından okunması.

data/web_search_stream.sse, 22 Aralık 2026'da GPT-6 Luna'nın LiteLLM 1.114.2 üzerinden verdiği
gerçek cevaptır. Kullanılmayan alanları çıkardım. Ağ httpx2.MockTransport ile taklit edilir.
"""

import json
import logging
from contextlib import aclosing
from pathlib import Path
from typing import Any

import httpx2
import pytest

from model_service.adapters.litellm import LiteLLMGateway
from model_service.domain.completion import (
    ChatMessage,
    Finished,
    ProviderError,
    StreamPart,
    TextChunk,
)
from model_service.domain.usage import TokenUsage
from model_service.domain.web_search import SearchStep, WebSource

pytestmark = pytest.mark.anyio
RECORDED = (Path(__file__).parent / "data" / "web_search_stream.sse").read_bytes()
MESSAGES = [ChatMessage("user", "Selam"), ChatMessage("assistant", "Merhaba")]
USAGE = {"input_tokens": 100, "output_tokens": 5}
TEXT = {"type": "response.output_text.delta", "delta": "Mer"}
STARTED = {"type": "response.web_search_call.in_progress"}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _ended(status: str, action: str | None = "search") -> dict[str, Any]:
    item = {
        "type": "web_search_call",
        "status": status,
        "action": {"type": action, "query": "gizli"},
    }
    return {"type": "response.output_item.done", "item": item}


def _last(kind: str = "completed", **fields: Any) -> dict[str, Any]:
    return {"type": f"response.{kind}", "response": {"usage": USAGE} | fields}


def _sse(*events: dict[str, Any]) -> bytes:
    return "".join(f"data: {json.dumps(event)}\n\n" for event in events).encode()


async def _read(
    content: bytes, *, status: int = 200, sent: list[httpx2.Request] | None = None
) -> list[StreamPart]:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if sent is not None:
            sent.append(request)
        return httpx2.Response(status, content=content)

    gateway = LiteLLMGateway("http://litellm:4000", "sk", transport=httpx2.MockTransport(answer))
    parts: list[StreamPart] = []
    async with aclosing(gateway.stream("m", "Kısa yaz.", MESSAGES, 100, "low", 2)) as stream:
        async for part in stream:
            parts.append(part)
    return parts


async def test_gercek_cevabin_metni_kaynaklari_ve_ucretli_aramalari_okunur() -> None:
    parts = await _read(RECORDED)

    text = "".join(part.text for part in parts if isinstance(part, TextChunk))
    assert text.startswith("**Bugün, 22 Aralık 2026** için bulabildiğim")
    assert text.endswith("fiyatları farklı olabilir.")
    # Üçüncü arama sınırı aştı, bu yüzden bitmedi ve ücreti alınmadı.
    billed = SearchStep("done", is_billed=True)
    started = SearchStep("started")
    assert [part for part in parts if isinstance(part, SearchStep)] == [
        *(started, billed),
        *(started, billed),
        *(started, SearchStep("failed")),
    ]
    sources = [part for part in parts if isinstance(part, WebSource)]
    assert len(sources) == 5
    assert sources[0] == WebSource(
        "https://www.investing.com/currencies/usd-try",
        "US Dollar to TRY | USD TRY Exchange Rate Today - Investing.com",
    )
    assert parts[-1] == Finished("stop", TokenUsage(12694, 344, 4483, 0, 116, web_search_calls=2))


async def test_istek_saklanmasin_der_ve_arama_sinirini_tasir() -> None:
    sent: list[httpx2.Request] = []

    await _read(_sse(_last()), sent=sent)

    assert sent[0].url.path == "/v1/responses"
    assert json.loads(sent[0].content) == {
        "model": "m",
        "instructions": "Kısa yaz.",
        "input": [
            {"role": "user", "content": "Selam"},
            {"role": "assistant", "content": "Merhaba"},
        ],
        "tools": [{"type": "web_search"}],
        "max_tool_calls": 2,
        "max_output_tokens": 100,
        "store": False,
        "stream": True,
        "reasoning": {"effort": "low"},
    }


async def test_sayfa_acmak_ucretsizdir_sayac_yoksa_biten_aramalar_sayilir() -> None:
    parts = await _read(
        _sse(STARTED, _ended("completed"), STARTED, _ended("completed", "open_page"), _last())
    )

    assert [part.is_billed for part in parts if isinstance(part, SearchStep)] == [
        *(False, True),
        *(False, False),
    ]
    assert parts[-1] == Finished("stop", TokenUsage(100, 5, web_search_calls=1))


@pytest.mark.parametrize(
    ("reason", "expected"), [("max_output_tokens", "length"), ("content_filter", "content_filter")]
)
async def test_eksik_biten_cevabin_nedeni_okunur(reason: str, expected: str) -> None:
    parts = await _read(_sse(TEXT, _last("incomplete", incomplete_details={"reason": reason})))

    assert isinstance(parts[-1], Finished)
    assert parts[-1].reason == expected


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (_sse(TEXT), "unfinished"),
        (_sse(TEXT, {"type": "response.failed", "response": {}}), "stream_error"),
        (_sse(TEXT, {"type": "error", "message": "gizli"}), "stream_error"),
        (_sse(TEXT, {"error": {"message": "gizli"}}), "stream_error"),
        (b"data: {bozuk\n\n", "invalid_chunk"),
    ],
    ids=["bitmeden_kesildi", "failed", "error_olayi", "litellm_hatasi", "bozuk_satir"],
)
async def test_yarida_kalan_cevap_hatadir(content: bytes, reason: str) -> None:
    with pytest.raises(ProviderError) as error:
        await _read(content)

    assert (error.value.reason, error.value.kind) == (reason, "interrupted")


async def test_reddedilen_istek_ucretsiz_sayilir() -> None:
    with pytest.raises(ProviderError) as error:
        await _read(b"{}", status=400)

    assert (error.value.kind, error.value.may_be_billed) == ("rejected", False)


async def test_aranan_metin_ne_parcalarda_ne_logda_gorunur(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)

    parts = await _read(_sse(STARTED, _ended("completed"), TEXT, _last()))

    assert "gizli" not in repr(parts)
    assert "gizli" not in caplog.text
