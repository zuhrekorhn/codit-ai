"""LiteLLM'in görsel ucunun okunması. Ağ httpx2.MockTransport ile taklit edilir.

Cevapların biçimi LiteLLM v1.114.2'nin fake-provider'la döndüğü cevaplardan alındı
(scripts/litellm_image_check.py, ADR 0010 "Görsel istekleri").
"""

import base64
import json
import logging
import traceback
from typing import Any

import httpx2
import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from media_jobs_service.adapters.litellm_images import LiteLLMImages, _GatewayKey
from media_jobs_service.ports.image_provider import (
    ImageInterruptedError,
    ImageProviderError,
    ImageRejectedError,
    ImageRequest,
    ImageResult,
    ImageTimedOutError,
    ImageUnreadableError,
)

pytestmark = pytest.mark.anyio

# Log'da, hatada ya da izde görünmemesi gereken metin.
SECRET = "gizli-ışık-7f3a"
REQUEST = ImageRequest("fake-image", f"Bir kedi {SECRET}", "1024x1024", "low", 1024, 1024)
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
USAGE = {"input_tokens": 34, "output_tokens": 272, "total_tokens": 306}
PORT_ERRORS = (
    ImageInterruptedError,
    ImageProviderError,
    ImageRejectedError,
    ImageTimedOutError,
    ImageUnreadableError,
)


def _answer(usage: dict[str, Any] | None = USAGE) -> dict[str, Any]:
    item = {"b64_json": base64.b64encode(PNG).decode(), "revised_prompt": SECRET}
    answer: dict[str, Any] = {"created": 1, "data": [item]}
    if usage is not None:
        answer["usage"] = usage
    return answer


def _failed(status: int, error_type: str | None, param: str | None = None) -> httpx2.Response:
    # LiteLLM'in hata gövdesi. message sağlayıcının metnini, yani isteğin parçasını taşıyabilir.
    error = {"message": f"litellm: {SECRET}", "type": error_type, "param": param, "code": "400"}
    return httpx2.Response(status, json={"error": error})


class FakeLiteLLM:
    """Her isteği sayar ve aynı cevabı verir. Hata isteği taşır, httpx2'nin gerçek hali gibi."""

    def __init__(self, answer: httpx2.Response | type[httpx2.TransportError]) -> None:
        self._answer = answer
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if isinstance(self._answer, httpx2.Response):
            return self._answer
        raise self._answer("Server disconnected without sending a response.", request=request)


@pytest.fixture
def spans() -> InMemorySpanExporter:
    return InMemorySpanExporter()


async def _generate(fake: FakeLiteLLM, spans: InMemorySpanExporter | None = None) -> ImageResult:
    provider = TracerProvider()
    if spans is not None:
        provider.add_span_processor(SimpleSpanProcessor(spans))
    images = LiteLLMImages(
        "http://litellm",
        "sk-anahtar",
        transport=httpx2.MockTransport(fake),
        tracer=provider.get_tracer("test"),
    )
    try:
        return await images.generate(REQUEST)
    finally:
        await images.aclose()


async def _error(fake: FakeLiteLLM, spans: InMemorySpanExporter | None = None) -> BaseException:
    with pytest.raises(PORT_ERRORS) as caught:
        await _generate(fake, spans)
    return caught.value


def _answered(caplog: pytest.LogCaptureFixture) -> logging.LogRecord:
    [record] = [r for r in caplog.records if r.getMessage() == "media.provider_answered"]
    return record


def _fields(record: logging.LogRecord) -> dict[str, Any]:
    return {key: vars(record)[key] for key in ("status", "error_type", "sent", "outcome")}


async def test_gorsel_ve_token_sayilari_okunur(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    fake = FakeLiteLLM(httpx2.Response(200, json=_answer()))

    result = await _generate(fake)

    assert result == ImageResult(PNG, 34, 272)
    [request] = fake.requests
    assert (request.method, request.url.path) == ("POST", "/v1/images/generations")
    assert request.headers["Authorization"] == "Bearer sk-anahtar"
    assert json.loads(request.content) == {
        "model": "fake-image",
        "prompt": REQUEST.prompt,
        "size": "1024x1024",
        "quality": "low",
        "n": 1,
        "output_format": "png",
    }
    record = _answered(caplog)
    assert record.levelno == logging.INFO
    assert _fields(record) == {"status": 200, "error_type": None, "sent": True, "outcome": "image"}
    assert isinstance(vars(record)["duration_ms"], int)


async def test_bildirilmeyen_token_bos_gelir() -> None:
    fake = FakeLiteLLM(httpx2.Response(200, json=_answer(usage=None)))

    assert await _generate(fake) == ImageResult(PNG, None, None)


@pytest.mark.parametrize(
    ("body", "tokens"),
    [
        # base64 bozuk: token'lar yine de okunur, ücret kesin yazılır.
        ({"data": [{"b64_json": "%%%", "revised_prompt": SECRET}], "usage": USAGE}, (34, 272)),
        # Görsel yok. Doğrulama hatası sağlayıcının metnini taşır.
        ({"data": [{"revised_prompt": SECRET}], "usage": USAGE}, (34, 272)),
        ({"data": [], "usage": USAGE}, (34, 272)),
        # Token sayısı da okunamıyor.
        ({"data": [{"b64_json": "%%%"}], "usage": {"input_tokens": SECRET}}, (None, None)),
        ("{yarım", (None, None)),
    ],
    ids=["base64", "gorsel-yok", "data-bos", "token-bozuk", "json-bozuk"],
)
async def test_okunamayan_cevap_tokenleriyle_bildirilir(
    body: dict[str, Any] | str,
    tokens: tuple[int | None, int | None],
    caplog: pytest.LogCaptureFixture,
) -> None:
    content = body.encode() if isinstance(body, str) else json.dumps(body).encode()

    error = await _error(FakeLiteLLM(httpx2.Response(200, content=content)))

    assert isinstance(error, ImageUnreadableError)
    assert (error.input_tokens, error.output_tokens) == tokens
    # Zincir boş: doğrulama hatası cevabın parçasını, yani sağlayıcının metnini taşır.
    assert (error.__cause__, error.__context__) == (None, None)
    assert SECRET not in "".join(traceback.format_exception(error))
    assert _fields(_answered(caplog))["outcome"] == "save_failed"


@pytest.mark.parametrize(
    ("answer", "error_class", "outcome", "error_type"),
    [
        (
            _failed(400, "image_generation_user_error"),
            ImageRejectedError,
            "rejected",
            "image_generation_user_error",
        ),
        # OpenAI desteklemediği boyutu da içerik reddiyle aynı türle döndürür (#607).
        (
            _failed(400, "image_generation_user_error", "size"),
            ImageProviderError,
            "provider_error",
            "unsupported_size",
        ),
        (
            _failed(400, "image_generation_user_error", "prompt"),
            ImageRejectedError,
            "rejected",
            "image_generation_user_error",
        ),
        # 400'ün başka türü içerik reddi değildir.
        (
            _failed(400, "invalid_request_error"),
            ImageProviderError,
            "provider_error",
            "invalid_request_error",
        ),
        (_failed(408, "timeout"), ImageTimedOutError, "timeout", "timeout"),
        (_failed(504, None), ImageTimedOutError, "timeout", None),
        (
            _failed(429, "throttling_error"),
            ImageProviderError,
            "provider_error",
            "throttling_error",
        ),
        # LiteLLM sağlayıcının 500'ünü de kesilen bağlantıyı da böyle döndürür (ADR 0010).
        (
            _failed(500, "internal_server_error"),
            ImageProviderError,
            "provider_error",
            "internal_server_error",
        ),
        (_failed(502, None), ImageProviderError, "provider_error", None),
        (_failed(503, None), ImageProviderError, "provider_error", None),
        # Kalıba uymayan tür log'a yazılmaz.
        (_failed(500, f"Tür {SECRET}"), ImageProviderError, "provider_error", "other"),
        (httpx2.Response(500, content=b"<html>"), ImageProviderError, "provider_error", None),
    ],
    ids=[
        "red",
        "boyut",
        "red-metin",
        "baska-400",
        "408",
        "504",
        "429",
        "500",
        "502",
        "503",
        "tur-bozuk",
        "html",
    ],
)
async def test_hata_kodu_sonuca_gider(
    answer: httpx2.Response,
    error_class: type[Exception],
    outcome: str,
    error_type: str | None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    error = await _error(FakeLiteLLM(answer))

    assert type(error) is error_class
    record = _answered(caplog)
    assert record.levelno == logging.WARNING
    assert _fields(record) == {
        "status": answer.status_code,
        "error_type": error_type,
        "sent": True,
        "outcome": outcome,
    }


@pytest.mark.parametrize("status", [401, 403, 404])
async def test_ayar_hatasi_error_yazilir(status: int, caplog: pytest.LogCaptureFixture) -> None:
    fake = FakeLiteLLM(_failed(status, "auth_error"))

    error = await _error(fake)

    assert isinstance(error, ImageProviderError)
    # Sabit anahtar yenilenemez, istek tekrarlanmaz.
    assert len(fake.requests) == 1
    assert _answered(caplog).levelno == logging.ERROR


@pytest.mark.parametrize(
    ("failure", "error_class", "outcome", "sent"),
    [
        # İstek gitmedi: ücret yok.
        (httpx2.ConnectError, ImageProviderError, "provider_error", False),
        (httpx2.ConnectTimeout, ImageProviderError, "provider_error", False),
        (httpx2.PoolTimeout, ImageProviderError, "provider_error", False),
        # İstek gitmiş olabilir: sağlayıcı ücret almış olabilir.
        (httpx2.ReadError, ImageInterruptedError, "interrupted", True),
        (httpx2.WriteError, ImageInterruptedError, "interrupted", True),
        (httpx2.RemoteProtocolError, ImageInterruptedError, "interrupted", True),
        (httpx2.ReadTimeout, ImageInterruptedError, "interrupted", True),
    ],
)
async def test_ag_hatasi_istegin_gidip_gitmedigine_gore_ayrilir(
    failure: type[httpx2.TransportError],
    error_class: type[Exception],
    outcome: str,
    sent: bool,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake = FakeLiteLLM(failure)

    error = await _error(fake)

    assert type(error) is error_class
    # Görselde tekrar yok: sağlayıcı ikinci isteği de ücretlendirirdi.
    assert len(fake.requests) == 1
    assert _fields(_answered(caplog)) == {
        "status": None,
        "error_type": failure.__name__,
        "sent": sent,
        "outcome": outcome,
    }


async def test_devre_acikken_istek_gitmez(caplog: pytest.LogCaptureFixture) -> None:
    fake = FakeLiteLLM(httpx2.ConnectError)
    images = LiteLLMImages("http://litellm", "sk-anahtar", transport=httpx2.MockTransport(fake))
    try:
        for _ in range(5):
            with pytest.raises(ImageProviderError):
                await images.generate(REQUEST)
        caplog.clear()
        with pytest.raises(ImageProviderError):
            await images.generate(REQUEST)
    finally:
        await images.aclose()

    assert len(fake.requests) == 5
    assert _fields(_answered(caplog)) == {
        "status": None,
        "error_type": "circuit_open",
        "sent": False,
        "outcome": "provider_error",
    }


@pytest.mark.parametrize(
    "answer",
    [
        httpx2.ReadError,
        httpx2.ConnectError,
        _failed(400, "image_generation_user_error"),
        _failed(500, f"Tür {SECRET}"),
        httpx2.Response(200, content=json.dumps({"data": [{"revised_prompt": SECRET}]}).encode()),
        httpx2.Response(200, json={"data": [{"b64_json": "%%%", "revised_prompt": SECRET}]}),
    ],
    ids=["kopma", "baglanamadi", "red", "500", "gorsel-yok", "base64"],
)
async def test_metin_hatada_logda_ve_izde_gorunmez(
    answer: httpx2.Response | type[httpx2.TransportError],
    caplog: pytest.LogCaptureFixture,
    spans: InMemorySpanExporter,
) -> None:
    caplog.set_level(logging.DEBUG)

    error = await _error(FakeLiteLLM(answer), spans)

    # Zincir boş: alttaki httpx2 hatası isteği, yani metni taşır.
    assert (error.__cause__, error.__context__) == (None, None)
    assert not hasattr(error, "request")
    assert SECRET not in "".join(traceback.format_exception(error))
    assert SECRET not in repr(error)
    for record in caplog.records:
        assert SECRET not in str(vars(record))
    assert spans.get_finished_spans()
    for span in spans.get_finished_spans():
        assert SECRET not in span.to_json()


def test_anahtar_repr_de_gorunmez() -> None:
    assert "sk-anahtar" not in repr(_GatewayKey("sk-anahtar"))
