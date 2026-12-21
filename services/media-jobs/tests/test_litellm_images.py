"""LiteLLM'in görsel ucunun okunması. Ağ httpx2.MockTransport ile taklit edilir.

Cevapların biçimi LiteLLM v1.114.2'nin fake-provider'la döndüğü cevaplardan alındı
(scripts/litellm_image_check.py, ADR 0010 "Görsel istekleri").
"""

import base64
import json
import traceback
from typing import Any

import httpx2
import pytest

from media_jobs_service.adapters.litellm_images import LiteLLMImages, _MasterKey
from media_jobs_service.ports.image_provider import (
    ImageProviderError,
    ImageRequest,
    ImageResult,
    ImageUnreadableError,
)

pytestmark = pytest.mark.anyio

# Hatada görünmemesi gereken metin.
SECRET = "gizli-ışık-7f3a"
REQUEST = ImageRequest("fake-image", f"Bir kedi {SECRET}", "1024x1024", "low", 1024, 1024)
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
USAGE = {"input_tokens": 34, "output_tokens": 272, "total_tokens": 306}
PORT_ERRORS = (ImageProviderError, ImageUnreadableError)


def _answer(usage: dict[str, Any] | None = USAGE) -> dict[str, Any]:
    item = {"b64_json": base64.b64encode(PNG).decode(), "revised_prompt": SECRET}
    answer: dict[str, Any] = {"created": 1, "data": [item]}
    if usage is not None:
        answer["usage"] = usage
    return answer


class FakeLiteLLM:
    """Her isteği sayar ve aynı cevabı verir."""

    def __init__(self, answer: httpx2.Response) -> None:
        self._answer = answer
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self._answer


async def _generate(fake: FakeLiteLLM) -> ImageResult:
    images = LiteLLMImages("http://litellm", "sk-anahtar", transport=httpx2.MockTransport(fake))
    try:
        return await images.generate(REQUEST)
    finally:
        await images.aclose()


async def _error(fake: FakeLiteLLM) -> BaseException:
    with pytest.raises(PORT_ERRORS) as caught:
        await _generate(fake)
    return caught.value


async def test_gorsel_ve_token_sayilari_okunur() -> None:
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
    body: dict[str, Any] | str, tokens: tuple[int | None, int | None]
) -> None:
    content = body.encode() if isinstance(body, str) else json.dumps(body).encode()

    error = await _error(FakeLiteLLM(httpx2.Response(200, content=content)))

    assert isinstance(error, ImageUnreadableError)
    assert (error.input_tokens, error.output_tokens) == tokens
    # Zincir boş: doğrulama hatası cevabın parçasını, yani sağlayıcının metnini taşır.
    assert (error.__cause__, error.__context__) == (None, None)
    assert SECRET not in "".join(traceback.format_exception(error))


async def test_200_disindaki_cevap_saglayici_hatasidir() -> None:
    error = await _error(FakeLiteLLM(httpx2.Response(500, json={"error": {"message": SECRET}})))

    assert isinstance(error, ImageProviderError)
    assert SECRET not in repr(error)


def test_anahtar_repr_de_gorunmez() -> None:
    assert "sk-anahtar" not in repr(_MasterKey("sk-anahtar"))
