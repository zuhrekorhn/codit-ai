"""Kullanım senaryosu: seçilen modelden cevabı akıtır ve sonunda gerçek maliyeti bildirir.

Kurallar contracts/openapi/model.yaml'daki createCompletion ucundadır. İş iki adımdır:

1. CreateCompletion isteği katalogla hazırlar. Buradaki hata HTTP durum koduyla döner.
2. Completion.events cevabı akıtır. Buradaki her sonuç akıştaki son olayla bildirilir.
"""

import asyncio
import logging
import random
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
from model_service.application.choose_key import KeyChooser
from model_service.application.completion_spending import SpendingRecord, SpendingRecords
from model_service.application.thinking_records import ThinkingRecords
from model_service.domain.completion import (
    CompletionDone,
    CompletionFailed,
    FailureCode,
    Finished,
    ProviderError,
    TextChunk,
)
from model_service.domain.extra_cost import ExtraCost
from model_service.domain.history import ModelLimits, fitted_for_each
from model_service.domain.key_choice import KEY_ERRORS, KeyRoute
from model_service.domain.key_cost import KeyCost, KeyCosts
from model_service.domain.message import ChatMessage, readable
from model_service.domain.pricing import TokenPrice, price_at
from model_service.domain.selection import (
    COMPLETION_DEADLINE,
    CatalogModel,
    ReasoningEffort,
    RoutingUnavailableError,
    marks_cache,
    searches,
    sees,
)
from model_service.domain.spending import CompletionSpending
from model_service.domain.system_prompt import SystemPrompt, with_search
from model_service.domain.thinking import expected_thinking
from model_service.domain.usage import (
    SearchSpending,
    TokenUsage,
    costs_differ,
    count_interrupted,
    usage_cost,
)
from model_service.domain.web_search import (
    MAX_SEARCHES,
    SEARCH_RESULT_TOKENS,
    SEARCH_TOOL_TOKENS,
    SearchLog,
    SearchStep,
    WebSource,
)
from model_service.ports.cancellations import CompletionCancellations
from model_service.ports.catalog import Catalog
from model_service.ports.claims import CompletionClaims
from model_service.ports.model_gateway import ModelGateway
from model_service.ports.spendings import CompletionSpendings
from model_service.ports.system_prompts import LivePrompt
from model_service.ports.thinking_counts import ThinkingCounts

logger = logging.getLogger(__name__)

# Durdurma işaretine bu aralıkla bakılır (contracts/openapi/model.yaml).
CANCEL_POLL_SECONDS = 0.5

# Cevap akarken harcama kaydı bu aralıkla yenilenir. Servis çökerse en çok bu kadar süredeki
# metnin tutarı kaybolur.
SPENDING_REFRESH_SECONDS = 2.0

# Aynı modeli yeniden denemeden önceki bekleme, saniye (contracts/openapi/model.yaml).
RETRY_DELAY_SECONDS = (0.2, 0.5)

# Sırada başka model varken susan model bu kadar beklenir (contracts/openapi/model.yaml).
FALLBACK_SILENCE_SECONDS = 30.0

# Bir model en çok bu kadar kez yeniden denenir, anahtar değişse de.
MAX_RETRIES = 2


def random_retry_delay() -> float:
    """Süre rastgeledir, yoksa aynı anda hata alan istekler aynı anda geri gelirdi."""
    return random.uniform(*RETRY_DELAY_SECONDS)  # noqa: S311 (güvenlikle ilgisi yok)


CompletionEvent = TextChunk | SearchStep | CompletionDone | CompletionFailed


@dataclass(frozen=True)
class CompletionRequest:
    message_id: uuid.UUID
    messages: Sequence[ChatMessage]
    primary_model_id: uuid.UUID
    fallback_model_id: uuid.UUID | None
    max_output_tokens: int
    deadline_at: datetime
    # Tahminin kararı. Rezerv buna göre ayrıldı.
    web_search: bool = False
    # messages'tan önceki bölümün özeti. Tahmindekiyle aynıdır.
    summary: str | None = None
    # Sohbet hep aynı anahtarı kullansın diye gelir. Log'a yazılmaz.
    conversation_id: uuid.UUID | None = None


class UnknownModelError(Exception):
    """Seçimdeki ana model katalogda yok ya da metin modeli değil."""


class CompletionExistsError(Exception):
    """Bu mesaj için cevap zaten üretildi ya da üretiliyor."""


class SystemPromptMissingError(Exception):
    """Yayında hiç sistem promptu yok. Sağlayıcı boş promptla çağrılmaz."""


@dataclass(frozen=True)
class _Candidate:
    """Çağrılacak model, isteğin geldiği andaki fiyatı ve bu istekteki cevap sınırıyla."""

    id: uuid.UUID
    gateway_model_name: str
    max_output_tokens: int
    reasoning_effort: ReasoningEffort | None
    # Sayısı gelmeyen cevapta ne kadar düşündüğü varsayılır. None ise bilinmiyor.
    thinking: int | None
    price: TokenPrice
    system_prompt: SystemPrompt
    max_searches: int
    cache_prompt: bool
    messages: Sequence[ChatMessage]
    # Denenecek anahtarlar, sırasıyla. Boş olmaz.
    routes: tuple[KeyRoute, ...]


class _Tries:
    """Sıradaki deneme: hangi model, hangi anahtarla, kaçıncı kez."""

    def __init__(self, candidates: Sequence[_Candidate]) -> None:
        self._waiting = list(candidates)
        self._start(self._waiting.pop(0))

    def _start(self, candidate: _Candidate) -> None:
        self.candidate = candidate
        self.number = 1
        # Sonraki çağrıdan önce beklenecek mi?
        self.wait = False
        self._routes = list(candidate.routes)
        self._busy_before = False

    @property
    def route(self) -> KeyRoute:
        return self._routes[0]

    @property
    def has_fallback(self) -> bool:
        """Bu model cevap veremezse denenecek başka bir model var mı?"""
        return bool(self._waiting)

    def advance(self, error: ProviderError) -> bool:
        """Hatadan sonraki denemeye geçer. Denenecek bir şey kalmadıysa False döner."""
        if self._same_model(error):
            self.number += 1
            return True
        # Bir sağlayıcının reddettiği içerik başkasına gönderilmez.
        if error.kind == "rejected" or not self._waiting:
            return False
        self._start(self._waiting.pop(0))
        return True

    def _same_model(self, error: ProviderError) -> bool:
        if self.number > MAX_RETRIES:
            return False
        if error.kind in KEY_ERRORS and len(self._routes) > 1:
            # Beklenmez, sorun önceki anahtardaydı.
            self._routes.pop(0)
            self.wait = False
            return True
        if error.kind == "transient" and not self._busy_before:
            self._busy_before = self.wait = True
            return True
        return False


class CreateCompletion:
    def __init__(
        self,
        catalog: Catalog,
        claims: CompletionClaims,
        cancellations: CompletionCancellations,
        spendings: CompletionSpendings,
        thinking: ThinkingCounts,
        gateway: ModelGateway,
        prompt: LivePrompt,
        keys: KeyChooser,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        cancel_poll_seconds: float = CANCEL_POLL_SECONDS,
        retry_delay: Callable[[], float] = random_retry_delay,
        spending_refresh_seconds: float = SPENDING_REFRESH_SECONDS,
        fallback_silence_seconds: float = FALLBACK_SILENCE_SECONDS,
    ) -> None:
        self._catalog = catalog
        self._claims = claims
        self._cancellations = cancellations
        self._records = SpendingRecords(spendings, spending_refresh_seconds)
        self._thinking = ThinkingRecords(thinking)
        self._gateway = gateway
        self._prompt = prompt
        self._keys = keys
        self._clock = clock
        self._cancel_poll_seconds = cancel_poll_seconds
        self._fallback_silence = fallback_silence_seconds
        self._retry_delay = retry_delay

    async def __call__(self, request: CompletionRequest) -> "Completion":
        """Modelleri katalogdan alır ve mesajı bu isteğe ayırır. Sağlayıcı henüz çağrılmaz."""
        started, now = time.monotonic(), self._clock()
        model = await self._catalog.model(request.primary_model_id)
        if model is None or model.kind != "text":
            raise UnknownModelError
        price = _price(model, now)
        if price is None:
            raise RoutingUnavailableError
        usable = [(model, price)]
        if request.fallback_model_id is not None:
            model = await self._catalog.model(request.fallback_model_id)
            price = None if model is None else _price(model, now)
            if model is not None and price is not None:
                usable.append((model, price))
        fitting = _trimmed(request, usable)
        # Sürüm bir kez okunur. Tekrar deneme ve yedek model de onu kullanır, cevap sürerken
        # yayına giren sürüm bu cevabı değiştirmez.
        system_prompt = await self._prompt.live()
        if system_prompt is None:
            raise SystemPromptMissingError
        candidates = [
            _candidate(model, price, messages, request, system_prompt, now, routes)
            for model, price, messages in fitting
            if (routes := await self._keys.routes(model, request.conversation_id))
        ]
        if not candidates or candidates[0].id != request.primary_model_id:
            # Ana modelin sağlayıcısında açık anahtar kalmamış.
            raise RoutingUnavailableError
        # En sona kalır: reddedilen istek mesajı harcamaz.
        if not await self._claims.claim(request.message_id):
            raise CompletionExistsError
        allowed = min(request.deadline_at - now, COMPLETION_DEADLINE).total_seconds()
        watch = CancellationWatch(
            self._cancellations, request.message_id, self._cancel_poll_seconds
        )
        return Completion(
            self._gateway,
            self._keys,
            watch,
            self._records,
            self._thinking,
            request,
            candidates,
            started,
            started + allowed,
            self._retry_delay,
            self._fallback_silence,
        )

    async def close(self, seconds: float) -> None:
        """Kapanışta çağrılır: süren yazmaları, ikisini birlikte, en çok bu kadar bekler."""
        await asyncio.gather(self._records.close(seconds), self._thinking.close(seconds))


def _price(model: CatalogModel, now: datetime) -> TokenPrice | None:
    """Model kullanılamıyorsa None. Durumuna bakılmaz: sonradan pasifleşen model de cevap verir."""
    if model.context_window is None or model.max_output_tokens is None:
        return None
    return price_at(model.prices, now)


def _candidate(
    model: CatalogModel,
    price: TokenPrice,
    messages: Sequence[ChatMessage],
    request: CompletionRequest,
    prompt: SystemPrompt,
    now: datetime,
    routes: tuple[KeyRoute, ...],
) -> _Candidate:
    # Yedek arayamıyorsa kendi isteği aramasız gider, "internette arayabilirsin" satırını almaz.
    can_search = request.web_search and prompt.search_text is not None and searches(model, [price])
    return _Candidate(
        model.id,
        model.gateway_model_name,
        min(request.max_output_tokens, model.max_output_tokens or 0),
        model.reasoning_effort,
        expected_thinking(model.reasoning_effort, model.average_thinking),
        price,
        with_search(prompt, now) if can_search else prompt,
        MAX_SEARCHES if can_search else 0,
        marks_cache(model, price),
        readable(messages, can_see=sees(model)),
        routes,
    )


def _trimmed(
    request: CompletionRequest, usable: Sequence[tuple[CatalogModel, TokenPrice]]
) -> list[tuple[CatalogModel, TokenPrice, Sequence[ChatMessage]]]:
    """Özeti ekler ve geçmişi her modele ayrı sığdırır. Sorunun sığmadığı yedek listeden çıkar.

    Tahmin de aynı kırpmayı yaptı, rezerv bu mesajlara göredir.
    """
    primary, *others = (_limits(model) for model, _ in usable)
    histories = fitted_for_each(
        request.messages,
        request.summary,
        primary,
        others[0] if others else None,
        web_search=request.web_search,
    )
    fitting: list[tuple[CatalogModel, TokenPrice, Sequence[ChatMessage]]] = []
    # Yedek yoksa ikinci geçmiş boşa kalır.
    for (model, price), messages in zip(usable, histories, strict=False):
        if messages is None:
            continue
        fitting.append((model, price, messages))
        dropped = len(request.messages) - len(messages)
        if dropped:
            logger.info(
                "history.trimmed",
                extra={
                    "message_id": str(request.message_id),
                    "model_id": str(model.id),
                    "dropped_messages": dropped,
                },
            )
    return fitting


def _limits(model: CatalogModel) -> ModelLimits:
    # Sınırı olmayan model _price'ta elendi.
    return ModelLimits(model.context_window or 0, model.max_output_tokens or 0)


class Completion:
    """Hazırlanmış tek bir cevap. started ve deadline, time.monotonic ile ölçülür."""

    def __init__(
        self,
        gateway: ModelGateway,
        keys: KeyChooser,
        watch: CancellationWatch,
        records: SpendingRecords,
        thinking: ThinkingRecords,
        request: CompletionRequest,
        candidates: Sequence[_Candidate],
        started: float,
        deadline: float,
        retry_delay: Callable[[], float],
        fallback_silence: float,
    ) -> None:
        self._gateway = gateway
        self._keys = keys
        self._watch = watch
        self._records = records
        self._thinking = thinking
        self._request = request
        self._candidates = candidates
        self._started = started
        self._deadline = deadline
        self._retry_delay = retry_delay
        self._fallback_silence = fallback_silence
        self._text = ""
        self._extra = ExtraCost()
        self._search = SearchLog()
        self._tried = candidates[0]
        self._route = candidates[0].routes[0]
        self._key_costs = KeyCosts()
        # Ana modelin biten denemelerinin ek tutarı. Yedeğe geçince artık değişmez.
        self._primary_cost = 0
        # İstek sağlayıcıda ve sonucu henüz ek tutara yazılmadı.
        self._calling = False

    async def events(self) -> AsyncGenerator[CompletionEvent]:
        """Metin ve aramaların durumu, sonra tek bir CompletionDone ya da CompletionFailed.

        Bir kez okunur. Çağıran contextlib.aclosing ile açar, yarıda bırakırsa sağlayıcıya
        giden çağrı da hemen kapanır ve o ana kadarki tutar kayda yazılır.
        """
        record = self._records.open(self._request.message_id)
        async with self._watch.running(), aclosing(self._attempts(record)) as events:
            try:
                async for event in events:
                    if isinstance(event, CompletionDone | CompletionFailed):
                        # Önce yazılır: chat olayı alamazsa harcamayı kayıttan öğrenir.
                        record.finish(CompletionSpending.of(event))
                        await record.written()
                    yield event
            finally:
                if not record.finished:
                    record.finish(self._interrupted())

    def _interrupted(self) -> CompletionSpending:
        """Sonuç gelmeden kesilen cevabın tutarı. Biten denemeler ek tutarda zaten vardır."""
        if self._calling:
            self._add_silent_failure(self._tried, may_think=True)
        # Hatanın kodu kayda girmez.
        return CompletionSpending.of(self._failed(self._tried, "provider_error"))

    async def _attempts(self, record: SpendingRecord) -> AsyncGenerator[CompletionEvent]:
        tries = _Tries(self._candidates)
        while True:
            candidate = tries.candidate
            try:
                await self._before_call(tries.wait)
            except CompletionCancelledError:
                # Şu an süren bir çağrı yok. Önceki denemelerin tutarı ek tutardadır.
                yield self._done(self._tried, Finished("cancelled", TokenUsage(0, 0)))
                return
            except TimeoutError:
                yield self._failed(candidate, "timeout")
                return
            self._tried, self._route = candidate, tries.route
            try:
                async with aclosing(self._attempt(tries, record)) as events:
                    async for event in events:
                        yield event
                return
            except CompletionCancelledError:
                yield self._done(candidate, Finished("cancelled", None))
                return
            except TimeoutError:
                self._add_silent_failure(candidate, may_think=True)
                yield self._failed(candidate, "timeout")
                return
            except ProviderError as error:
                self._calling = False
                record.call_ended()
                self._log_failure(tries, error)
                await self._keys.failed(tries.route, error)
                if error.may_be_billed:
                    # Çöken sağlayıcı düşünmeye başlamamış sayılır, susan model başlamış olabilir.
                    self._add_silent_failure(candidate, may_think=error.kind == "interrupted")
                self._settle(tries)
                # Kullanıcı metni görmeye başladıysa cevap baştan yazılamaz.
                goes_on = not self._answering() and tries.advance(error)
            if not goes_on:
                yield self._failed(candidate, "provider_error")
                return

    async def _before_call(self, wait: bool) -> None:
        """Geçici hatadan sonra bekler, sonra durdurma işaretine ve süreye bakar."""
        if wait:
            async with self._watch.limit(self._remaining()):
                await asyncio.sleep(self._retry_delay())
        await self._watch.check()
        if self._remaining() <= 0:
            raise TimeoutError

    def _answering(self) -> bool:
        """Metin geldi ya da arama başladı mı? İkinci deneme aramanın ücretini yeniden ödetirdi."""
        return bool(self._text) or self._search.started > 0

    async def _attempt(
        self, tries: _Tries, record: SpendingRecord
    ) -> AsyncGenerator[TextChunk | SearchStep | CompletionDone]:
        candidate = tries.candidate
        self._extra.call_started()
        await record.call_starts(lambda: self._if_lost(candidate))
        self._calling = True
        stream = self._gateway.stream(
            tries.route.gateway_model_name,
            candidate.system_prompt.text,
            candidate.messages,
            candidate.max_output_tokens,
            candidate.reasoning_effort,
            candidate.max_searches,
            candidate.cache_prompt,
            self._fallback_silence if tries.has_fallback else None,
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
                if isinstance(part, WebSource):
                    self._search.add_source(part)
                    continue
                if isinstance(part, TextChunk):
                    self._text += part.text
                else:
                    self._search.add_step(part)
                yield part

    def _done(self, candidate: _Candidate, finished: Finished) -> CompletionDone:
        usage = finished.usage or self._count(candidate)
        estimated = finished.usage is None or usage.counted_by_gateway
        if estimated:
            self._add_counted(candidate, usage)
        elif finished.reason != "cancelled":
            self._extra.add_reported(usage, candidate.reasoning_effort)
        self._thinking.add(candidate.id, candidate.reasoning_effort, usage)
        cost = usage_cost(usage, candidate.price)
        self._compare_cost(candidate, cost, finished.gateway_cost)
        return CompletionDone(
            model_id=candidate.id,
            fallback_from_model_id=self._fallback_from(candidate),
            finish_reason=finished.reason,
            usage=usage,
            price=candidate.price.for_input(usage.input_tokens),
            cost=cost,
            usage_estimated=estimated,
            latency_ms=self._latency_ms(),
            system_prompt_version=candidate.system_prompt.version,
            reasoning_effort=candidate.reasoning_effort,
            platform_cost=self._extra.total,
            cost_notes=self._extra.notes,
            search=SearchSpending.of(usage.web_search_calls, candidate.price),
            sources=self._search.sources,
            key_costs=self._by_key(cost + self._extra.total),
            fallback_from_cost=self._fallback_cost(candidate),
        )

    def _failed(self, candidate: _Candidate, code: FailureCode) -> CompletionFailed:
        # Hiç metin gelmediyse sağlayıcının ne saydığı bilinmez, sayılar boş kalır.
        usage = self._count(candidate) if self._text else None
        search = SearchSpending.of(self._search.billed, candidate.price)
        if usage is not None:
            self._add_counted(candidate, usage)
        cost = search.cost if usage is None else usage_cost(usage, candidate.price)
        return CompletionFailed(
            model_id=candidate.id,
            fallback_from_model_id=self._fallback_from(candidate),
            code=code,
            usage=usage,
            price=None if usage is None else candidate.price.for_input(usage.input_tokens),
            cost=cost,
            usage_estimated=usage is not None,
            latency_ms=self._latency_ms(),
            system_prompt_version=candidate.system_prompt.version,
            reasoning_effort=candidate.reasoning_effort,
            platform_cost=self._extra.total,
            cost_notes=self._extra.notes,
            search=search,
            key_costs=self._by_key(cost + self._extra.total),
            fallback_from_cost=self._fallback_cost(candidate),
        )

    def _settle(self, tries: _Tries) -> None:
        """Biten denemenin tutarını anahtarına ve modeline yazar."""
        self._key_costs.settle(tries.route.key_id, self._extra.total)
        if tries.candidate is self._candidates[0]:
            self._primary_cost = self._extra.total

    def _by_key(self, total: int) -> tuple[KeyCost, ...]:
        return self._key_costs.split(self._route.key_id, total)

    def _if_lost(self, candidate: _Candidate) -> CompletionSpending:
        """Servis şu an, bu denemenin ortasında çökerse kayıtta kalacak tahmin."""
        usage, price, limit = self._count(candidate), candidate.price, candidate.max_output_tokens
        thinking = candidate.thinking
        extra = self._extra.if_lost()
        if self._text:
            extra.add_counted(usage, price, thinking, limit)
        else:
            extra.add_silent_failure(usage.input_tokens, price, thinking, limit)
        self._add_search(extra, candidate, usage.input_tokens)
        search = SearchSpending.of(self._search.billed, price)
        # Metin gelmediyse giriş ek tutardadır ve sayılar boş kalır (_failed'deki gibi).
        counted = usage if self._text else None
        used = price.for_input(usage.input_tokens) if self._text else None
        cost = search.cost if counted is None else usage_cost(counted, price)
        return CompletionSpending(
            state="running",
            model_id=candidate.id,
            fallback_from_model_id=self._fallback_from(candidate),
            input_tokens=None if counted is None else counted.input_tokens,
            output_tokens=None if counted is None else counted.output_tokens,
            input_per_mtok=None if used is None else used.input_per_mtok,
            output_per_mtok=None if used is None else used.output_per_mtok,
            cost=cost,
            platform_cost=extra.total,
            cost_notes=extra.notes,
            usage_estimated=counted is not None,
            latency_ms=self._latency_ms(),
            system_prompt_version=candidate.system_prompt.version,
            reasoning_effort=candidate.reasoning_effort,
            web_search_calls=search.calls,
            web_search_cost=search.cost,
            web_search_per_call=search.per_call,
            key_costs=self._by_key(cost + extra.total),
            fallback_from_cost=self._fallback_cost(candidate),
        )

    def _add_search(self, extra: ExtraCost, candidate: _Candidate, input_tokens: int) -> None:
        """Sayısı gelmeyen aramalı cevabın görünmeyen girişini ve bitmeyen aramasını yazar."""
        if candidate.max_searches:
            hidden = SEARCH_TOOL_TOKENS + SEARCH_RESULT_TOKENS * self._search.billed
            extra.add_search(hidden, self._search.unfinished, input_tokens, candidate.price)

    def _add_counted(self, candidate: _Candidate, usage: TokenUsage) -> None:
        """Sayıları tahmin edilen cevabın düşünmesini ek tutara yazar."""
        self._extra.add_counted(
            usage, candidate.price, candidate.thinking, candidate.max_output_tokens
        )
        self._add_search(self._extra, candidate, usage.input_tokens)

    def _add_silent_failure(self, candidate: _Candidate, *, may_think: bool) -> None:
        if self._text:
            # Metni gelen cevabın girişi cost'a yazılır, burada ikinci kez sayılmaz.
            return
        thinking = candidate.thinking if may_think else 0
        input_tokens = self._count(candidate).input_tokens
        self._extra.add_silent_failure(
            input_tokens, candidate.price, thinking, candidate.max_output_tokens
        )
        self._add_search(self._extra, candidate, input_tokens)

    def _count(self, candidate: _Candidate) -> TokenUsage:
        messages = candidate.messages
        sent = (candidate.system_prompt.text, *(message.text for message in messages))
        images = sum(image.measured_tokens for message in messages for image in message.images)
        return count_interrupted(sent, self._text, self._search.billed, images)

    def _fallback_from(self, candidate: _Candidate) -> uuid.UUID | None:
        primary = self._candidates[0]
        return None if candidate is primary else primary.id

    def _fallback_cost(self, candidate: _Candidate) -> int:
        return 0 if candidate is self._candidates[0] else self._primary_cost

    def _remaining(self) -> float:
        return self._deadline - time.monotonic()

    def _latency_ms(self) -> int:
        return int((time.monotonic() - self._started) * 1000)

    def _compare_cost(self, candidate: _Candidate, cost: int, gateway_cost: int | None) -> None:
        """Sağlayıcı fiyatını değiştirdiyse LiteLLM'in tutarı benimkinden ayrılır."""
        if gateway_cost is None or not costs_differ(cost, gateway_cost):
            return
        logger.warning(
            "completion.cost_mismatch",
            extra={
                "message_id": str(self._request.message_id),
                "model_id": str(candidate.id),
                "cost": cost,
                "gateway_cost": gateway_cost,
            },
        )

    def _log_failure(self, tries: _Tries, error: ProviderError) -> None:
        # Sonraki deneme cevap verirse bu hata son olayda görünmez, yalnızca burada kalır.
        # Yanlış ayarı ben düzeltirim, bu yüzden hata düzeyinde yazılır.
        logger.log(
            logging.ERROR if error.kind in KEY_ERRORS else logging.WARNING,
            "completion.attempt_failed",
            extra={
                "message_id": str(self._request.message_id),
                "model_id": str(tries.candidate.id),
                "reason": error.reason,
                "kind": error.kind,
                "attempt": tries.number,
                "key_id": str(tries.route.key_id),
                "text_started": bool(self._text),
                "searches_started": self._search.started,
            },
        )
