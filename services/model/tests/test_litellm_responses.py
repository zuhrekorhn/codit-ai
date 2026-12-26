"""Aramalı cevabın /v1/responses akışından okunması.

data/web_search_stream.sse, 22 Aralık 2026'da GPT-6 Luna'nın LiteLLM 1.114.2 üzerinden verdiği
gerçek cevaptır. Kullanılmayan alanları çıkardım. Ağ httpx2.MockTransport ile taklit edilir.
"""

import json
import logging
from contextlib import aclosing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2
import pytest

from model_service.adapters.litellm import LiteLLMGateway
from model_service.adapters.litellm_responses import responses_body
from model_service.domain.completion import Finished, ProviderError, StreamPart, TextChunk
from model_service.domain.message import ChatMessage, InputImage
from model_service.domain.pricing import TokenPrice
from model_service.domain.usage import TokenUsage, usage_cost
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


def _failed(code: str) -> dict[str, Any]:
    error = {"code": code, "message": "gizli"}
    return {"type": "response.failed", "response": {"error": error}}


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
    # LiteLLM'in tutarı Luna'nın fiyatıyla yaptığım hesaba eşit: token'lar 103.793, iki arama
    # 2.000.000.
    usage = TokenUsage(12694, 344, 4483, 0, 116, web_search_calls=2)
    assert parts[-1] == Finished("stop", usage, gateway_cost=2_103_793)
    since = datetime(2026, 12, 17, tzinfo=UTC)
    luna = TokenPrice(
        10_000_000, 50_000_000, 1_000_000, 12_500_000, since, web_search_per_call=1_000_000
    )
    assert usage_cost(usage, luna) == 2_103_793


async def test_litellm_fiyatini_bilmedigi_modelde_tutar_bildirmez() -> None:
    (last,) = await _read(_sse(_last(usage={**USAGE, "cost": 0})))

    assert last == Finished("stop", TokenUsage(100, 5), gateway_cost=None)


async def test_istek_saklanmasin_der_ve_arama_sinirini_tasir() -> None:
    sent: list[httpx2.Request] = []

    await _read(_sse(_last()), sent=sent)

    assert sent[0].url.path == "/v1/responses"
    assert json.loads(sent[0].content) == {
        "model": "m",
        "input": [
            {"role": "developer", "content": "Kısa yaz."},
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


async def test_gorsel_aramali_istekte_de_gider() -> None:
    photo = InputImage(640, 480, "image/png", "QUJD")

    body = responses_body("m", "", [ChatMessage("user", "Bu ne?", (photo,))], 100, None, 2)

    assert body["input"][1]["content"] == [
        {"type": "input_image", "image_url": "data:image/png;base64,QUJD", "detail": "high"},
        {"type": "input_text", "text": "Bu ne?"},
    ]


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


@pytest.mark.parametrize(
    ("event", "kind"),
    [
        (_failed("invalid_prompt"), "rejected"),
        (_failed("bio_policy"), "rejected"),
        (_failed("server_error"), "interrupted"),
        (_failed("rate_limit_exceeded"), "interrupted"),
        ({"type": "error", "code": "invalid_prompt", "message": "gizli"}, "rejected"),
        ({"type": "error", "error": {"code": 400, "message": "gizli"}}, "rejected"),
        ({"type": "error", "error": {"code": "503", "message": "gizli"}}, "interrupted"),
    ],
)
async def test_akis_acildiktan_sonra_gelen_red_taninir(event: dict[str, Any], kind: str) -> None:
    with pytest.raises(ProviderError) as error:
        await _read(_sse({"type": "response.created", "response": {}}, event))

    assert error.value.kind == kind
    assert "gizli" not in str(error.value)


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
