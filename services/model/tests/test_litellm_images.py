"""LiteLLM'in görsel ucunun okunması. Ağ httpx2.MockTransport ile taklit edilir.

Cevabın biçimi 20 Aralık 2026'da LiteLLM v1.114.2'nin sahte sağlayıcıyla döndüğü cevaptan alındı.
"""

import base64
import json
from typing import Any

import httpx2
import pytest

from model_service.adapters.litellm_images import LiteLLMImages
from model_service.domain.completion import ProviderError
from model_service.domain.generated_image import ImageTokens, content_type_of

pytestmark = pytest.mark.anyio
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 8
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 "
USAGE = {
    "input_tokens": 34,
    "output_tokens": 1568,
    "total_tokens": 1602,
    "input_tokens_details": {"text_tokens": 34, "image_tokens": 0},
}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _answer(image: bytes = PNG, usage: dict[str, Any] | None = USAGE) -> dict[str, Any]:
    item = {"b64_json": base64.b64encode(image).decode(), "revised_prompt": "başka metin"}
    answer: dict[str, Any] = {"created": 1, "data": [item]}
    if usage is not None:
        answer["usage"] = usage
    return answer


class FakeLiteLLM:
    """Her isteği sayar ve aynı cevabı verir."""

    def __init__(self, answer: httpx2.Response | Exception) -> None:
        self._answer = answer
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if isinstance(self._answer, Exception):
            raise self._answer
        return self._answer


async def _generate(fake: FakeLiteLLM) -> Any:
    images = LiteLLMImages("http://litellm", "anahtar", transport=httpx2.MockTransport(fake))
    try:
        return await images.generate("fake-image", "Bir kedi", "1536x1024", "medium")
    finally:
        await images.aclose()


async def test_gorsel_ve_token_sayilari_okunur() -> None:
    fake = FakeLiteLLM(httpx2.Response(200, json=_answer()))

    image = await _generate(fake)

    assert (image.content, image.content_type) == (PNG, "image/png")
    assert image.tokens == ImageTokens(34, 1568)
    (request,) = fake.requests
    assert (request.method, request.url.path) == ("POST", "/v1/images/generations")
    assert request.headers["Authorization"] == "Bearer anahtar"
    assert json.loads(request.content) == {
        "model": "fake-image",
        "prompt": "Bir kedi",
        "size": "1536x1024",
        "quality": "medium",
        "n": 1,
        "output_format": "png",
    }


@pytest.mark.parametrize(
    "usage",
    [
        None,
        # Sağlayıcı sayı göndermeyince LiteLLM sıfır yazar.
        {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
    ],
)
async def test_token_sayisi_gelmezse_bilinmiyor_sayilir(usage: dict[str, Any] | None) -> None:
    image = await _generate(FakeLiteLLM(httpx2.Response(200, json=_answer(usage=usage))))

    assert image.tokens is None


@pytest.mark.parametrize(
    ("content", "expected"),
    [(PNG, "image/png"), (JPEG, "image/jpeg"), (WEBP, "image/webp"), (b"<svg>", None)],
    ids=["png", "jpeg", "webp", "svg"],
)
def test_tur_baytlarin_imzasindan_bulunur(content: bytes, expected: str | None) -> None:
    assert content_type_of(content) == expected


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (httpx2.Response(200, json=_answer(image=b"<svg onload=alert(1)>")), "unknown_image_type"),
        (httpx2.Response(200, json={"created": 1, "data": []}), "invalid_image"),
        (httpx2.Response(200, json={"created": 1, "data": [{"b64_json": "%%%"}]}), "invalid_image"),
        (
            httpx2.Response(200, json={"created": 1, "data": [{"url": "https://x"}]}),
            "invalid_image",
        ),
        (httpx2.Response(200, content=b"<html>"), "invalid_image"),
    ],
)
async def test_gorsel_olmayan_cevap_reddedilir(answer: httpx2.Response, reason: str) -> None:
    with pytest.raises(ProviderError) as raised:
        await _generate(FakeLiteLLM(answer))

    assert (raised.value.reason, raised.value.kind, raised.value.may_be_billed) == (
        reason,
        "interrupted",
        True,
    )


@pytest.mark.parametrize(
    ("status", "kind", "may_be_billed"),
    [
        # OpenAI içerik kuralına takılan isteği de ücretlendirebiliyor (#350).
        (400, "rejected", True),
        (401, "misconfigured", False),
        (404, "misconfigured", False),
        (429, "transient", False),
        (500, "transient", True),
        (502, "transient", True),
        (503, "transient", True),
        (504, "interrupted", True),
    ],
)
async def test_hata_kodlari_tek_istekle_doner(status: int, kind: str, may_be_billed: bool) -> None:
    fake = FakeLiteLLM(httpx2.Response(status, json={"error": {"message": "kullanıcının metni"}}))

    with pytest.raises(ProviderError) as raised:
        await _generate(fake)

    assert (raised.value.reason, raised.value.kind) == (str(status), kind)
    assert raised.value.may_be_billed is may_be_billed
    assert len(fake.requests) == 1


@pytest.mark.parametrize(
    ("error", "kind", "may_be_billed"),
    [
        (httpx2.ReadTimeout("yavaş"), "interrupted", True),
        (httpx2.RemoteProtocolError("koptu"), "interrupted", True),
        (httpx2.ConnectError("yok"), "transient", False),
    ],
)
async def test_ag_hatasi_tekrar_denenmez(error: Exception, kind: str, may_be_billed: bool) -> None:
    fake = FakeLiteLLM(error)

    with pytest.raises(ProviderError) as raised:
        await _generate(fake)

    assert (raised.value.reason, raised.value.kind) == (type(error).__name__, kind)
    assert raised.value.may_be_billed is may_be_billed
    assert len(fake.requests) == 1
