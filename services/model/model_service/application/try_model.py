"""Admin'in deneme isteği: modeli kullanıcılara açmadan önce çalışıp çalışmadığını gösterir."""

import asyncio
import base64
import dataclasses
import time
import uuid
from contextlib import aclosing
from dataclasses import dataclass
from typing import Literal

from model_service.application.choose_key import KeyChooser
from model_service.domain.completion import Finished, ProviderError, TextChunk
from model_service.domain.generated_image import GeneratedImage, ImageContentType
from model_service.domain.image_options import ImageOption, OptionKey
from model_service.domain.key_choice import KeyRoute
from model_service.domain.managed_model import (
    InvalidFieldError,
    KindMismatchError,
    ManagedModel,
    can_search,
)
from model_service.domain.media_cost import REQUEST_TOKENS, TYPICAL_INPUT_TOKENS
from model_service.domain.message import ChatMessage
from model_service.domain.model_change import ImageOptionsIncompleteError
from model_service.domain.model_try import ModelTry, TryError, TryUnavailableError, try_error
from model_service.domain.selection import ReasoningEffort
from model_service.domain.usage import TokenUsage
from model_service.domain.web_search import MAX_SEARCHES
from model_service.ports.image_gateway import ImageGateway
from model_service.ports.managed_models import ManagedModels
from model_service.ports.model_gateway import ModelDirectory, ModelGateway
from model_service.ports.try_events import TryEvents

# Gerçek modelde her deneme ücretlidir, bu yüzden soru ve cevap kısadır. Sınır yine de geniş, çünkü
# düşünme token'ları da ondan düşer. Eski Claude modellerinde orta düşünmenin payı tek başına 2.048.
SYSTEM_PROMPT = "Kısa cevap ver."
QUESTION = "Merhaba"
MAX_OUTPUT_TOKENS = 4_000
# Sistem promptu yöneticinin kendi sorusuyla denenir ve cevap uzun olabilir. Sınır daha kısadır,
# yoksa cevap süreye takılır ve hiç görünmezdi.
MAX_PROMPT_OUTPUT_TOKENS = 2_500
TIME_LIMIT_SECONDS = 20.0

# Görsel denemesi en ucuz satırla yapılır (#350'de düşük kare ~0,025 $). Metin kısa ve sabittir.
IMAGE_PROMPT = "Mavi bir gökyüzünde tek bir beyaz bulut."
DEFAULT_IMAGE_OPTION: OptionKey = ("square", "low")
# Bütün isteğin süresi: model listesine bakmak, olayı yazmak ve görseli beklemek. Ölçümde görsel
# 7,5-10 saniye sürdü. Sınır BFF'nin ilk bayt sınırından (30 sn) kısa olmalı, yoksa panel cevabı
# göremezdi; olayın sonucu beklediği süreden (try_events.RESULT_HOLD) de kısa olmalı.
IMAGE_TIME_LIMIT_SECONDS = 25.0
# Bu kadardan az süre kaldıysa görsel istenmez, çünkü cevap gelmeden kesilip ücreti boşa giderdi.
MIN_IMAGE_SECONDS = 1.0


@dataclass(frozen=True)
class TryImage:
    """Denemenin görseli. Saklanmaz, yalnızca cevapta döner."""

    content_type: ImageContentType
    data_base64: str
    width: int
    height: int


@dataclass(frozen=True)
class Ask:
    """Metin modeline giden prompt ve soru. Verilmezse sabit, kısa bir deneme sorulur."""

    system_prompt: str
    question: str
    web_search: bool = False


DEFAULT_ASK = Ask(SYSTEM_PROMPT, QUESTION)


@dataclass(frozen=True)
class TryResult:
    """error None ise model cevap verdi. cost None ise tutar bilinmiyor, 0 ise ücret beklenmiyor."""

    error: TryError | None
    answer: str | None
    latency_ms: int
    usage: TokenUsage | None
    cost: int | None
    image: TryImage | None = None


class TryModel:
    def __init__(
        self,
        models: ManagedModels,
        directory: ModelDirectory,
        gateway: ModelGateway,
        images: ImageGateway,
        events: TryEvents,
        keys: KeyChooser,
    ) -> None:
        self._models = models
        self._directory = directory
        self._gateway = gateway
        self._images = images
        self._events = events
        self._keys = keys

    async def __call__(
        self,
        model_id: uuid.UUID,
        reasoning_effort: ReasoningEffort | Literal["saved"] | None = "saved",
        image_option: OptionKey | None = None,
        ask: Ask | None = None,
    ) -> TryResult:
        """Ayar "saved" ise katalogdaki kullanılır, None ise model ayarsız denenir.

        image_option yalnızca görsel modelinde verilir, verilmezse en ucuz satır denenir. ask
        yalnızca metin modelinde verilir: sistem promptunun bir sürümü böyle denenir.
        """
        model = await self._models.get(model_id)
        if model.kind == "image" and ask is not None:
            raise KindMismatchError
        if model.kind == "image":
            if reasoning_effort != "saved":
                raise InvalidFieldError("reasoning_effort")
            return await self._try_image(model, image_option or DEFAULT_IMAGE_OPTION)
        if image_option is not None:
            raise InvalidFieldError("options")
        # Cevap sınırı yalnızca metin modelinde doludur (tables.py, token_limits).
        if model.max_output_tokens is None:
            raise KindMismatchError
        limit = MAX_OUTPUT_TOKENS if ask is None else MAX_PROMPT_OUTPUT_TOKENS
        ask = ask or DEFAULT_ASK
        # Modelin arama yeteneği henüz açılmamış olabilir: yönetici aramayı açmadan önce dener.
        if ask.web_search and not can_search(
            model.kind, model.provider, model.current_price.amounts
        ):
            raise InvalidFieldError("web_search")
        effort = model.reasoning_effort if reasoning_effort == "saved" else reasoning_effort
        started = time.monotonic()
        route, known = await self._route(model)
        attempt = ModelTry(
            uuid.uuid4(), model_id, effort, model.current_price.for_tokens(), key_id=route.key_id
        )
        # İstek ücretli. Servis istek sürerken çökerse harcamanın izi bu olayda kalır.
        await self._events.start(attempt)
        answer: str | None = None
        error: TryError | None = None
        finished: Finished | None = None
        may_be_billed = True
        if not known:
            error = "unknown_model"
            may_be_billed = False
        else:
            try:
                async with asyncio.timeout(TIME_LIMIT_SECONDS):
                    answer, finished = await self._ask(
                        route.gateway_model_name,
                        min(limit, model.max_output_tokens),
                        effort,
                        ask,
                    )
            except TimeoutError:
                error = "timeout"
            except ProviderError as failure:
                await self._keys.failed(route, failure)
                error = try_error(failure.reason)
                may_be_billed = failure.may_be_billed
        latency_ms = round((time.monotonic() - started) * 1000)
        attempt = dataclasses.replace(
            attempt,
            error=error,
            finish_reason=finished.reason if finished else None,
            usage=finished.usage if finished else None,
            may_be_billed=may_be_billed,
            latency_ms=latency_ms,
        )
        await self._events.finish(attempt)
        return TryResult(error, answer, latency_ms, attempt.usage, attempt.cost)

    async def _try_image(self, model: ManagedModel, key: OptionKey) -> TryResult:
        """Bütün istek tek bir süre sınırına sığar (IMAGE_TIME_LIMIT_SECONDS)."""
        # fal'daki model LiteLLM'de değildir, denenemez.
        if model.gateway != "litellm":
            raise KindMismatchError
        option = next((o for o in model.image_options if (o.aspect, o.quality) == key), None)
        if option is None:
            raise ImageOptionsIncompleteError((key,))
        loop = asyncio.get_running_loop()
        started, deadline = time.monotonic(), loop.time() + IMAGE_TIME_LIMIT_SECONDS
        try:
            async with asyncio.timeout_at(deadline):
                # Tekrarlar süreye sığmaz. Liste gelmezse modele hiç istek gitmez, olay da yok.
                route, known = await self._route(model, retry=False)
        except TimeoutError:
            raise TryUnavailableError from None
        attempt = ModelTry(
            uuid.uuid4(), model.id, None, model.current_price.for_tokens(), key_id=route.key_id
        )
        # Olayın yazılması süre sınırında kesilmez, yoksa ücretli isteğin izi kalmayabilirdi.
        await self._events.start(attempt)
        error: TryError | None = None
        generated: GeneratedImage | None = None
        may_be_billed = True
        if not known:
            error, may_be_billed = "unknown_model", False
        elif deadline - loop.time() < MIN_IMAGE_SECONDS:
            error, may_be_billed = "timeout", False
        else:
            try:
                async with asyncio.timeout_at(deadline):
                    generated = await self._images.generate(
                        route.gateway_model_name, IMAGE_PROMPT, option.size, option.quality
                    )
            except TimeoutError:
                error = "timeout"
            except ProviderError as failure:
                await self._keys.failed(route, failure)
                error = try_error(failure.reason)
                may_be_billed = failure.may_be_billed
        latency_ms = round((time.monotonic() - started) * 1000)
        attempt = dataclasses.replace(
            attempt,
            error=error,
            finish_reason="stop" if generated else None,
            usage=None if generated is None else _image_usage(generated, option),
            may_be_billed=may_be_billed,
            latency_ms=latency_ms,
        )
        await self._events.finish(attempt)
        image = None
        if generated is not None:
            encoded = base64.b64encode(generated.content).decode()
            image = TryImage(generated.content_type, encoded, option.width, option.height)
        return TryResult(error, None, latency_ms, attempt.usage, attempt.cost, image)

    async def _route(self, model: ManagedModel, *, retry: bool = True) -> tuple[KeyRoute, bool]:
        """Modeli açan ilk sağlam anahtar ve modelin LiteLLM'de bulunup bulunmadığı."""
        routes = await self._keys.routes(model)
        for route in routes:
            if await self._directory.knows(route.gateway_model_name, retry=retry):
                return route, True
        # Sağlayıcının bütün anahtarları kapalıysa liste boştur.
        return next(iter(routes), KeyRoute(None, model.gateway_model_name)), False

    async def _ask(
        self,
        model_name: str,
        max_output_tokens: int,
        effort: ReasoningEffort | None,
        ask: Ask,
    ) -> tuple[str, Finished]:
        question = [ChatMessage("user", ask.question)]
        parts = self._gateway.stream(
            model_name,
            ask.system_prompt,
            question,
            max_output_tokens,
            effort,
            MAX_SEARCHES if ask.web_search else 0,
        )
        texts: list[str] = []
        async with aclosing(parts):
            async for part in parts:
                match part:
                    case TextChunk(text):
                        texts.append(text)
                    case Finished():
                        return "".join(texts), part
        # Geçit yarıda kalan cevapta kendisi hata verir, buraya gelinmez.
        raise ProviderError("no_finish", "interrupted")


def _image_usage(generated: GeneratedImage, option: ImageOption) -> TokenUsage | None:
    """Sağlayıcı sayı göndermediyse sayılar tablodan ve tipik girişten gelir."""
    if generated.tokens is not None:
        return TokenUsage(generated.tokens.input_tokens, generated.tokens.output_tokens)
    if option.expected_output_tokens is None:
        return None
    typical_input = min(TYPICAL_INPUT_TOKENS, len(IMAGE_PROMPT.encode()) + REQUEST_TOKENS)
    return TokenUsage(typical_input, option.expected_output_tokens, estimated_from_catalog=True)
