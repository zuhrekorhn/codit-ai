"""LiteLLM'in görsel ucu (ports/image_provider.py arayüzünün gerçek hali).

Cevap OpenAI'ın biçimindedir: data[0].b64_json görselin kendisi, usage token sayılarıdır.
Sağlayıcının değiştirdiği metin (revised_prompt) okunmaz. Hangi cevabın hangi sonuca gittiği
contracts/events/README.md'deki "Hata kodları" tablosunda, LiteLLM'in ölçülen davranışı
ADR 0010'un "Görsel istekleri" bölümündedir.

Gizlilik: httpx2'nin hatası isteği, yani metni taşır. Port hataları bu yüzden except bloğunun
dışında kurulur, zincirleri (__cause__, __context__) boş kalır. Cevabın doğrulama hatası da
cevabın parçasını taşıdığı için zincire girmez. Hata gövdesinden yalnızca error.type ve error.param
okunur. Tür kalıba uymuyorsa "other" yazılır, param log'a hiç yazılmaz.

Her çağrı log'a tek satır yazar: media.provider_answered. İptal edilen çağrı (uygulamanın süresi
doldu ya da servis kapanıyor) yazılmaz, onun sonucunu görev yazar.
"""

import base64
import binascii
import logging
import re
import time
from dataclasses import dataclass
from typing import Literal

import httpx2
from codit_platform.http_client import CircuitOpenError, ServiceClient, ServiceUnavailableError
from opentelemetry import trace
from pydantic import BaseModel, Field, ValidationError

from media_jobs_service.ports.image_provider import (
    ImageInterruptedError,
    ImageKeyRefusedError,
    ImageProviderError,
    ImageRejectedError,
    ImageRequest,
    ImageResult,
    ImageTimedOutError,
    ImageUnreadableError,
)

logger = logging.getLogger(__name__)

PATH = "/v1/images/generations"
# Tek isteğin okuma sınırı. Süreyi uygulama koyar (GeneratorLimits.provider_timeout). Bu sınır
# işin son tarihinden uzundur, uygulamanın sayacından önce dolmaz (test_time_budget.py).
READ_SECONDS = 300.0

# Anahtar çalışmıyor ya da bu modeli açmıyor. Admin'in bakması gerekir.
_KEY_REFUSED = frozenset({401, 402, 403, 404})
# LiteLLM ya da sağlayıcı bekleme süresinin dolduğunu söyledi. Ücret alınmış olabilir.
_TIMED_OUT = frozenset({408, 504})
_REJECTED_TYPE = "image_generation_user_error"
# OpenAI desteklemediği boyutu da _REJECTED_TYPE ile döndürür, farkı error.param söyler. Log'a kendi
# adıyla yazılır, çünkü sebep kullanıcının metni değil, katalogdaki boyuttur (#607).
_SIZE_PARAM = "size"
_UNSUPPORTED_SIZE = "unsupported_size"
_ERROR_TYPE = re.compile(r"[a-z_]{1,64}")
# İstek LiteLLM'e hiç gitmeden biten ağ hataları. Diğerlerinde gitmiş olabilir.
_NOT_SENT = (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout)

# Çağrının log'a yazılan sonucu. "image": görsel geldi, işin sonucu kayda bağlı. Diğerleri
# işin hata kodudur.
Outcome = Literal["image", "save_failed", "rejected", "timeout", "provider_error", "interrupted"]


class _GatewayKey:
    """LiteLLM'in anahtarını her isteğe ekler (http_client.TokenSource). repr'de görünmez."""

    def __init__(self, key: str) -> None:
        self._key = key

    def __repr__(self) -> str:
        return "_GatewayKey(***)"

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


class _ErrorDetail(BaseModel):
    type: str | None = None
    # Türü bilinmeyen bir değer error.type'ın okunmasını bozmasın diye object.
    param: object = None


class _ErrorBody(BaseModel):
    error: _ErrorDetail | None = None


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
        key: str,
        *,
        read_timeout: float = READ_SECONDS,
        transport: httpx2.AsyncBaseTransport | None = None,
        tracer: trace.Tracer | None = None,
    ) -> None:
        # Görselde tekrar yok (retry=False), 502-504 de kesin cevap sayılır. Devreyi yalnızca
        # ağ hatası açar. LiteLLM'in kendisi de görseli tekrar denemez (ADR 0010).
        self._client = ServiceClient(
            "litellm/images",
            base_url,
            read_timeout=read_timeout,
            transient_statuses=frozenset(),
            auth=_GatewayKey(key),
            transport=transport,
            tracer=tracer,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def generate(self, request: ImageRequest) -> ImageResult:
        started = time.monotonic()
        answer = await self._call(request)
        _log(answer, started)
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
        try:
            response = await self._client.post(PATH, json=body, retry=False)
        except CircuitOpenError:
            # Devre açık: istek gönderilmedi. ServiceUnavailableError'dan önce yakalanmalı.
            return _Answer("provider_error", sent=False, error_type="circuit_open")
        except ServiceUnavailableError as error:
            return _network(error.__cause__)
        if response.status_code == 200:
            return _read(response.content)
        return _refused(response.status_code, response.content)


def _network(cause: BaseException | None) -> _Answer:
    name = type(cause).__name__ if cause is not None else "unknown"
    if isinstance(cause, _NOT_SENT):
        return _Answer("provider_error", sent=False, error_type=name)
    # ReadTimeout olmamalı: READ_SECONDS işin son tarihinden uzun.
    return _Answer("interrupted", sent=True, error_type=name)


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


def _refused(status: int, content: bytes) -> _Answer:
    error = _error_detail(content)
    error_type = _error_type(error)
    if status == 400 and error_type == _REJECTED_TYPE:
        if error.param == _SIZE_PARAM:
            return _Answer("provider_error", True, status, error_type=_UNSUPPORTED_SIZE)
        return _Answer("rejected", sent=True, status=status, error_type=error_type)
    if status in _TIMED_OUT:
        return _Answer("timeout", sent=True, status=status, error_type=error_type)
    return _Answer("provider_error", sent=True, status=status, error_type=error_type)


def _error_detail(content: bytes) -> _ErrorDetail:
    try:
        return _ErrorBody.model_validate_json(content).error or _ErrorDetail()
    except ValidationError:
        return _ErrorDetail()


def _error_type(error: _ErrorDetail) -> str | None:
    if error.type is None:
        return None
    return error.type if _ERROR_TYPE.fullmatch(error.type) else "other"


def _error(answer: _Answer) -> Exception:
    match answer.outcome:
        case "rejected":
            return ImageRejectedError()
        case "timeout":
            return ImageTimedOutError()
        case "interrupted":
            return ImageInterruptedError()
        case "save_failed":
            return ImageUnreadableError(answer.input_tokens, answer.output_tokens)
        case _:
            if answer.status in _KEY_REFUSED:
                return ImageKeyRefusedError(answer.status)
            # Sabit bir sebep: durum kodu ya da ağ hatasının sınıfı. Sağlayıcının metni değil.
            return ImageProviderError(answer.error_type or f"status {answer.status}")


def _log(answer: _Answer, started: float) -> None:
    if answer.status in _KEY_REFUSED:
        level = logging.ERROR
    elif answer.outcome == "image":
        level = logging.INFO
    else:
        level = logging.WARNING
    logger.log(
        level,
        "media.provider_answered",
        extra={
            "status": answer.status,
            "error_type": answer.error_type,
            "duration_ms": round((time.monotonic() - started) * 1000),
            "sent": answer.sent,
            "outcome": answer.outcome,
        },
    )
