"""LiteLLM'in görsel ucu (ports/image_gateway.py arayüzünün gerçek hali).

Cevap OpenAI'ın biçimindedir: data[0].b64_json görselin kendisi, usage token sayılarıdır.
Sağlayıcının değiştirdiği metin (revised_prompt) okunmaz.
"""

import base64
import binascii

import httpx2
from codit_platform.http_client import CircuitOpenError, ServiceClient, ServiceUnavailableError
from pydantic import BaseModel, ValidationError

from model_service.adapters.litellm import MasterKey, network_error
from model_service.domain.completion import ProviderError, ProviderErrorKind
from model_service.domain.generated_image import GeneratedImage, ImageTokens, content_type_of
from model_service.domain.image_options import ImageQuality

# Tek isteğin en uzun süresi. Çağıran bundan kısa bir sınır koyabilir (asyncio.timeout).
READ_TIMEOUT_SECONDS = 120.0

_STATUS_KINDS: dict[int, ProviderErrorKind] = {
    401: "misconfigured",
    402: "misconfigured",
    403: "misconfigured",
    404: "misconfigured",
    408: "interrupted",
    429: "transient",
    504: "interrupted",
}
# Görselde 400 ücretsiz sayılmaz: OpenAI içerik kuralına takılan isteği de ücretlendirebiliyor
# (#350). Metindeki listeden bu yüzden çıkarıldı.
_UNBILLED_STATUSES = frozenset({401, 402, 403, 404, 405, 409, 413, 415, 422, 429})


class _Image(BaseModel):
    b64_json: str


class _Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0


class _Answer(BaseModel):
    data: list[_Image]
    usage: _Usage | None = None


class LiteLLMImages:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        read_timeout: float = READ_TIMEOUT_SECONDS,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        # Görsel istemcisi metninkinden ayrıdır: devresi ayrı açılır, 502-504 de tekrar edilmez.
        self._client = ServiceClient(
            "litellm/images",
            base_url,
            read_timeout=read_timeout,
            transient_statuses=frozenset(),
            auth=MasterKey(api_key),
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def generate(
        self, model: str, prompt: str, size: str, quality: ImageQuality
    ) -> GeneratedImage:
        body = {
            "model": model,
            "prompt": prompt,
            "size": size,
            "quality": quality,
            "n": 1,
            "output_format": "png",
        }
        try:
            response = await self._client.post("/v1/images/generations", json=body, retry=False)
        except CircuitOpenError as error:
            raise ProviderError("circuit_open", "circuit_open", may_be_billed=False) from error
        except ServiceUnavailableError as error:
            raise network_error(error.__cause__ or error) from error
        if response.status_code != 200:
            raise _status_error(response.status_code)
        return _image(response.content)


def _image(content: bytes) -> GeneratedImage:
    try:
        answer = _Answer.model_validate_json(content)
        data = base64.b64decode(answer.data[0].b64_json, validate=True)
    except (ValidationError, IndexError, binascii.Error):
        # Doğrulama hatası cevabın parçasını taşır, zincire eklenmez.
        raise ProviderError("invalid_image", "interrupted") from None
    content_type = content_type_of(data)
    if content_type is None:
        raise ProviderError("unknown_image_type", "interrupted")
    usage = answer.usage or _Usage()
    # Sağlayıcı sayı göndermeyince LiteLLM 0 yazar. Görselin token'ı 0 olamaz.
    tokens = (
        None if usage.output_tokens == 0 else ImageTokens(usage.input_tokens, usage.output_tokens)
    )
    return GeneratedImage(data, content_type, tokens)


def _status_error(status: int) -> ProviderError:
    kind = _STATUS_KINDS.get(status, "rejected" if 400 <= status < 500 else "transient")
    return ProviderError(str(status), kind, may_be_billed=status not in _UNBILLED_STATUSES)
