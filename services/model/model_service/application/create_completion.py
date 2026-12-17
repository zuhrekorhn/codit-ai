"""Kullanım senaryosu: seçilen modelden cevabı akıtır ve sonunda gerçek maliyeti bildirir.

Kurallar contracts/openapi/model.yaml'daki createCompletion ucundadır. İş iki adımdır:

1. CreateCompletion isteği katalogla hazırlar. Buradaki hata HTTP durum koduyla döner.
2. Completion.events cevabı akıtır. Buradaki her sonuç akıştaki son olayla bildirilir.
"""

import dataclasses
import logging
import time
import uuid
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass
from datetime import UTC, datetime

from model_service.application.cancel_completion import (
    CancellationWatch,
    CompletionCancelledError,
)
from model_service.domain.completion import (
    ChatMessage,
    CompletionDone,
    CompletionFailed,
    FailureCode,
    Finished,
    ProviderError,
    TextChunk,
)
from model_service.domain.history import messages_to_drop
from model_service.domain.pricing import TokenPrice, price_at
from model_service.domain.selection import (
    COMPLETION_DEADLINE,
    CatalogModel,
    RoutingUnavailableError,
)
from model_service.domain.system_prompt import SYSTEM_PROMPT, SystemPrompt
from model_service.domain.usage import TokenUsage, count_interrupted, usage_cost
from model_service.ports.cancellations import CompletionCancellations
from model_service.ports.catalog import Catalog
from model_service.ports.claims import CompletionClaims
from model_service.ports.model_gateway import ModelGateway

logger = logging.getLogger(__name__)

# Durdurma işaretine bu aralıkla bakılır (contracts/openapi/model.yaml).
CANCEL_POLL_SECONDS = 0.5

CompletionEvent = TextChunk | CompletionDone | CompletionFailed


@dataclass(frozen=True)
class CompletionRequest:
    message_id: uuid.UUID
    messages: Sequence[ChatMessage]
    primary_model_id: uuid.UUID
    fallback_model_id: uuid.UUID | None
    max_output_tokens: int
    deadline_at: datetime


class UnknownModelError(Exception):
    """Seçimdeki ana model katalogda yok ya da metin modeli değil."""


class CompletionExistsError(Exception):
    """Bu mesaj için cevap zaten üretildi ya da üretiliyor."""


@dataclass(frozen=True)
class _Candidate:
    """Çağrılacak model, isteğin geldiği andaki fiyatı ve bu istekteki cevap sınırıyla."""

    id: uuid.UUID
    gateway_model_name: str
    context_window: int
    max_output_tokens: int
    price: TokenPrice


class CreateCompletion:
    def __init__(
        self,
        catalog: Catalog,
        claims: CompletionClaims,
        cancellations: CompletionCancellations,
        gateway: ModelGateway,
        *,
        system_prompt: SystemPrompt = SYSTEM_PROMPT,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        cancel_poll_seconds: float = CANCEL_POLL_SECONDS,
    ) -> None:
        self._catalog = catalog
        self._claims = claims
        self._cancellations = cancellations
        self._gateway = gateway
        self._system_prompt = system_prompt
        self._clock = clock
        self._cancel_poll_seconds = cancel_poll_seconds

    async def __call__(self, request: CompletionRequest) -> "Completion":
        """Modelleri katalogdan alır ve mesajı bu isteğe ayırır. Sağlayıcı henüz çağrılmaz."""
        started, now = time.monotonic(), self._clock()
        model = await self._catalog.model(request.primary_model_id)
        if model is None or model.kind != "text":
            raise UnknownModelError
        primary = _candidate(model, request, now)
        if primary is None:
            raise RoutingUnavailableError
        request = _trimmed(request, primary)
        candidates = [primary]
        if request.fallback_model_id is not None:
            model = await self._catalog.model(request.fallback_model_id)
            fallback = None if model is None else _candidate(model, request, now)
            if fallback is not None:
                candidates.append(fallback)
        # En sona kalır: reddedilen istek mesajı harcamaz.
        if not await self._claims.claim(request.message_id):
            raise CompletionExistsError
        allowed = min(request.deadline_at - now, COMPLETION_DEADLINE).total_seconds()
        watch = CancellationWatch(
            self._cancellations, request.message_id, self._cancel_poll_seconds
        )
        return Completion(
            self._gateway,
            watch,
            self._system_prompt,
            request,
            candidates,
            started,
            started + allowed,
        )


def _candidate(model: CatalogModel, request: CompletionRequest, now: datetime) -> _Candidate | None:
    """Modelin durumuna bakılmaz: seçimden sonra pasifleşen model de cevap verir."""
    price = price_at(model.prices, now)
    if price is None or model.context_window is None or model.max_output_tokens is None:
        return None
    limit = min(request.max_output_tokens, model.max_output_tokens)
    return _Candidate(model.id, model.gateway_model_name, model.context_window, limit, price)


def _trimmed(request: CompletionRequest, primary: _Candidate) -> CompletionRequest:
    """Geçmişi ana modele sığdırır. Tahmin de aynı kırpmayı yaptı, rezerv bu mesajlara göredir.

    Yedek için yeniden kırpılmaz. Kırpılmış geçmişe sığmayan yedeği tahmin seçimden çıkarmıştır.
    """
    dropped = messages_to_drop(
        [message.text for message in request.messages],
        primary.context_window - primary.max_output_tokens,
    )
    if dropped:
        logger.info(
            "history.trimmed",
            extra={"message_id": str(request.message_id), "dropped_messages": dropped},
        )
    return dataclasses.replace(request, messages=request.messages[dropped:])


class Completion:
    """Hazırlanmış tek bir cevap. started ve deadline, time.monotonic ile ölçülür."""

    def __init__(
        self,
        gateway: ModelGateway,
        watch: CancellationWatch,
        system_prompt: SystemPrompt,
        request: CompletionRequest,
        candidates: Sequence[_Candidate],
        started: float,
        deadline: float,
    ) -> None:
        self._gateway = gateway
        self._watch = watch
        self._system_prompt = system_prompt
        self._request = request
        self._candidates = candidates
        self._started = started
        self._deadline = deadline
        self._text = ""

    async def events(self) -> AsyncGenerator[CompletionEvent]:
        """Metin parçaları, sonra tek bir CompletionDone ya da CompletionFailed.

        Bir kez okunur. Çağıran contextlib.aclosing ile açar, yarıda bırakırsa sağlayıcıya
        giden çağrı da hemen kapanır.
        """
        async with self._watch.running(), aclosing(self._attempts()) as events:
            async for event in events:
                yield event

    async def _attempts(self) -> AsyncGenerator[CompletionEvent]:
        tried = self._candidates[0]
        for candidate in self._candidates:
            try:
                await self._watch.check()
            except CompletionCancelledError:
                # Bu model çağrılmadı. Önceki varsa metin vermeden hata vermişti, ücreti sayılmaz.
                yield self._done(tried, Finished("cancelled", TokenUsage(0, 0)))
                return
            tried = candidate
            try:
                async with aclosing(self._attempt(candidate)) as events:
                    async for event in events:
                        yield event
                return
            except CompletionCancelledError:
                yield self._done(candidate, Finished("cancelled", None))
                return
            except TimeoutError:
                yield self._failed(candidate, "timeout")
                return
            except ProviderError as error:
                self._log_failure(candidate, error)
                # Kullanıcı metni görmeye başladıysa başka bir model baştan yazamaz.
                if self._text or candidate is self._candidates[-1]:
                    yield self._failed(candidate, "provider_error")
                    return

    async def _attempt(self, candidate: _Candidate) -> AsyncGenerator[TextChunk | CompletionDone]:
        if self._remaining() <= 0:
            raise TimeoutError
        stream = self._gateway.stream(
            candidate.gateway_model_name,
            self._system_prompt.text,
            self._request.messages,
            candidate.max_output_tokens,
        )
        async with aclosing(stream):
            while True:
                # Süre her parça için ayrı kurulur. yield sırasında açık kalsaydı izleyicinin
                # gittiği an ile sayaç birbirine karışırdı.
                async with self._watch.limit(self._remaining()):
                    part = await anext(stream)
                if isinstance(part, Finished):
                    yield self._done(candidate, part)
                    return
                self._text += part.text
                yield part

    def _done(self, candidate: _Candidate, finished: Finished) -> CompletionDone:
        usage = finished.usage or self._counted()
        return CompletionDone(
            model_id=candidate.id,
            fallback_from_model_id=self._fallback_from(candidate),
            finish_reason=finished.reason,
            usage=usage,
            price=candidate.price.for_input(usage.input_tokens),
            cost=usage_cost(usage, candidate.price),
            usage_estimated=finished.usage is None,
            latency_ms=self._latency_ms(),
            system_prompt_version=self._system_prompt.version,
        )

    def _failed(self, candidate: _Candidate, code: FailureCode) -> CompletionFailed:
        # Hiç metin gelmediyse sağlayıcının ne saydığı bilinmez, sayılar boş kalır.
        usage = self._counted() if self._text else None
        return CompletionFailed(
            model_id=candidate.id,
            fallback_from_model_id=self._fallback_from(candidate),
            code=code,
            usage=usage,
            price=None if usage is None else candidate.price.for_input(usage.input_tokens),
            cost=0 if usage is None else usage_cost(usage, candidate.price),
            usage_estimated=usage is not None,
            latency_ms=self._latency_ms(),
            system_prompt_version=self._system_prompt.version,
        )

    def _counted(self) -> TokenUsage:
        sent = (self._system_prompt.text, *(message.text for message in self._request.messages))
        return count_interrupted(sent, self._text)

    def _fallback_from(self, candidate: _Candidate) -> uuid.UUID | None:
        primary = self._candidates[0]
        return None if candidate is primary else primary.id

    def _remaining(self) -> float:
        return self._deadline - time.monotonic()

    def _latency_ms(self) -> int:
        return int((time.monotonic() - self._started) * 1000)

    def _log_failure(self, candidate: _Candidate, error: ProviderError) -> None:
        # Yedek cevap verirse bu hata son olayda görünmez, yalnızca burada kalır.
        logger.warning(
            "completion.attempt_failed",
            extra={
                "message_id": str(self._request.message_id),
                "model_id": str(candidate.id),
                "reason": error.reason,
                "kind": error.kind,
                "text_started": bool(self._text),
            },
        )
