"""LiteLLM'in görsel ucu (ports/image_provider.py arayüzünün gerçek hali).

Cevap OpenAI'ın biçimindedir: data[0].b64_json görselin kendisi, usage token sayılarıdır.
Sağlayıcının değiştirdiği metin (revised_prompt) okunmaz. Hangi cevabın hangi sonuca gittiği
contracts/events/README.md'deki "Hata kodları" tablosunda, LiteLLM'in ölçülen davranışı
ADR 0010'un "Görsel istekleri" bölümündedir.

Gizlilik: httpx2'nin hatası isteği, yani metni taşır. Port hataları bu yüzden except bloğunun
dışında kurulur, zincirleri (__cause__, __context__) boş kalır. Cevabın doğrulama hatası da
cevabın parçasını taşıdığı için zincire girmez.

Şimdilik 200 dışındaki her cevap provider_error olur, ağ hatası olduğu gibi çıkar. Tablonun
kalanı (red, 408/504, ağ hatasının istek gidip gitmediğine göre ayrılması) ve log satırı sıradaki
parçada.
"""

import base64
import binascii
from dataclasses import dataclass
from typing import Literal

import httpx2
from codit_platform.http_client import ServiceClient
from pydantic import BaseModel, Field, ValidationError

from media_jobs_service.ports.image_provider import (
    ImageProviderError,
    ImageRequest,
    ImageResult,
    ImageUnreadableError,
)

PATH = "/v1/images/generations"
# Tek isteğin okuma sınırı. Süreyi uygulama koyar (GeneratorLimits.provider_timeout). Bu sınır
# işin son tarihinden uzundur, uygulamanın sayacından önce dolmaz (test_time_budget.py).
READ_SECONDS = 300.0

# Çağrının sonucu. "image": görsel geldi, işin sonucu kayda bağlı. Diğerleri işin hata kodu.
Outcome = Literal["image", "save_failed", "rejected", "timeout", "provider_error", "interrupted"]


class _MasterKey:
    """LiteLLM'in anahtarını her isteğe ekler (http_client.TokenSource). repr'de görünmez."""

    def __init__(self, key: str) -> None:
        self._key = key

    def __repr__(self) -> str:
        return "_MasterKey(***)"

    async def token(self) -> str:
        return self._key

    def invalidate(self, token: str) -> bool:
        """Anahtar reddedildiyse ayar yanlıştır, istek tekrarlanmaz."""
        return False


class _Image(BaseModel):
    b64_json: str


class _Images(BaseModel):
    data: list[_Image] = Field(min_length=1)


class _Usage(BaseModel):
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


class _Billed(BaseModel):
    usage: _Usage | None = None


@dataclass(frozen=True)
class _Answer:
    """Bir çağrının sonucu. Hata nesnesi taşımaz, yalnızca sınıfı ve sabit adları."""

    outcome: Outcome
    sent: bool
    status: int | None = None
    error_type: str | None = None
    result: ImageResult | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class LiteLLMImages:
    def __init__(
        self,
        base_url: str,
        master_key: str,
        *,
        read_timeout: float = READ_SECONDS,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        # Görselde tekrar yok (retry=False), 502-504 de kesin cevap sayılır. Devreyi yalnızca
        # ağ hatası açar. LiteLLM'in kendisi de görseli tekrar denemez (ADR 0010).
        self._client = ServiceClient(
            "litellm/images",
            base_url,
            read_timeout=read_timeout,
            transient_statuses=frozenset(),
            auth=_MasterKey(master_key),
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def generate(self, request: ImageRequest) -> ImageResult:
        answer = await self._call(request)
        if answer.result is not None:
            return answer.result
        # Bu satır hiçbir except bloğunun içinde değil: hatanın zinciri boş kalır.
        raise _error(answer)

    async def _call(self, request: ImageRequest) -> _Answer:
        body = {
            "model": request.gateway_model_name,
            "prompt": request.prompt,
            "size": request.size,
            "quality": request.quality,
            "n": 1,
            "output_format": "png",
        }
        response = await self._client.post(PATH, json=body, retry=False)
        if response.status_code == 200:
            return _read(response.content)
        return _Answer("provider_error", True, response.status_code)


def _read(content: bytes) -> _Answer:
    """200 cevabı. Token sayıları görselden ayrı okunur, görsel bozuksa da ücret bilinsin."""
    try:
        usage = _Billed.model_validate_json(content).usage or _Usage()
    except ValidationError:
        # Doğrulama hatası cevabın parçasını taşır. Yalnızca "okunamadı" bilgisi kalır.
        usage = _Usage()
    # LiteLLM bildirilmeyen sayıya 0 yazar. 0'ın "bilinmiyor" sayılması domain/amounts.py'de.
    tokens = (usage.input_tokens, usage.output_tokens)
    try:
        encoded = _Images.model_validate_json(content).data[0].b64_json
        data = base64.b64decode(encoded, validate=True)
    except (ValidationError, binascii.Error):
        return _Answer("save_failed", True, 200, input_tokens=tokens[0], output_tokens=tokens[1])
    return _Answer("image", True, 200, result=ImageResult(data, *tokens))


def _error(answer: _Answer) -> Exception:
    if answer.outcome == "save_failed":
        return ImageUnreadableError(answer.input_tokens, answer.output_tokens)
    # Sabit bir sebep: durum kodu. Sağlayıcının metni değil.
    return ImageProviderError(f"status {answer.status}")
