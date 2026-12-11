"""Servisler arası HTTP istemcisi: zaman aşımı, en fazla 2 tekrar, akan cevap, izleme.

Bir servis başka bir servisi çağırırken bunu kullanır (ör. chat → billing rezerv). Servisin
adapters/ katmanı bu sınıfı sarar, application katmanı onu ports/ arayüzü üzerinden görür.

Kurallar (CONTRIBUTING, Mimari kurallar; contracts/openapi/README.md):

- Her denemenin bir süre sınırı vardır. Bağlanma ve okuma ayrı ayrı sınırlanır.
- Yalnızca geçici hatalar tekrar denenir: ağ hatası, zaman aşımı, 502, 503 ve 504. En fazla
  2 tekrar yapılır, aralar artar ve rastgele seçilir. Böylece çöken bir servise bütün
  istemciler aynı anda yüklenmez. Servisler arası istekler doğal anahtar taşıdığı için
  (README, 3. bölüm) tekrar güvenlidir.
- 4xx kesin bir cevaptır, tekrar denenmez (ör. account'un 429 trial_exhausted cevabı).
  500 de denenmez, çünkü kod hatası tekrar edince düzelmez. Bu cevaplar çağırana döner.
- Tekrar denenmemesi gereken uçlar retry=False ile çağrılır (ör. model'in
  /internal/completions ucu). Akan cevap (stream) hiç tekrar denenmez.
- Servis cevap veremezse ServiceUnavailableError fırlatılır. API katmanı bunu
  503 service_unavailable olarak döner.
- Devre kesici: üst üste 5 çağrı başarısız olursa devre açılır ve 30 saniye boyunca o
  servise istek gönderilmez, çağıran hemen ServiceUnavailableError alır. Süre dolunca tek
  bir deneme isteği gider. Başarılıysa devre kapanır, değilse 30 saniye daha açık kalır.
  Tekrarları olan bir çağrı tek bir sonuç sayılır. 4xx ve 500 başarısızlık sayılmaz,
  çünkü servis ayakta ve cevap veriyor.
- Her deneme kendi CLIENT adımını (span) açar ve traceparent başlığıyla izi sürdürür.
  Log'a ve ize istek ya da cevap gövdesi yazılmaz.
"""

import asyncio
import enum
import logging
import random
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from types import TracebackType
from typing import Any, Self

import httpx2
from opentelemetry import trace
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

logger = logging.getLogger(__name__)
_propagator = TraceContextTextMapPropagator()

# İlk denemeden sonra en fazla bu kadar tekrar yapılır.
MAX_RETRIES = 2
# Bağlanma ve okuma için varsayılan süre sınırları (saniye). Çağıran değiştirebilir.
CONNECT_TIMEOUT_SECONDS = 2.0
READ_TIMEOUT_SECONDS = 5.0
# Akan cevapta iki parça arasında beklenen en uzun süre. model 15 saniyede bir ping
# gönderir (model.yaml), sınır bunun iki katıdır.
STREAM_READ_TIMEOUT_SECONDS = 30.0
# Tekrardan önceki bekleme: n. tekrarda 0 ile base * 2^(n-1) arasında rastgele bir süre.
RETRY_BASE_DELAY_SECONDS = 0.2
# Devre üst üste bu kadar başarısız çağrıdan sonra açılır ve bu kadar saniye açık kalır.
FAILURE_THRESHOLD = 5
RESET_TIMEOUT_SECONDS = 30.0

# Servisin şu an cevap veremediğini söyleyen durum kodları.
_TRANSIENT_STATUSES = frozenset({502, 503, 504})


class ServiceUnavailableError(Exception):
    """Çağrılan servis cevap veremedi: ağ hatası, zaman aşımı ya da 502/503/504."""

    def __init__(self, service: str) -> None:
        super().__init__(f"{service} is unavailable")
        self.service = service


class _TransientStatusError(Exception):
    """Denemenin geçici bir durum koduyla bittiğini bildirir. Dışarı çıkmaz."""


class _State(enum.Enum):
    CLOSED = "closed"  # istekler gider
    OPEN = "open"  # istek gönderilmez, süre dolunca bir deneme yapılır
    HALF_OPEN = "half_open"  # deneme isteği sürüyor, diğer istekler gönderilmez


class _CircuitBreaker:
    """Bir servisin devre kesicisi. Süreç içinde tutulur, her kopyanın kendi devresi olur."""

    def __init__(
        self, service: str, failure_threshold: int, reset_timeout: float, clock: Callable[[], float]
    ) -> None:
        self._service = service
        self._failure_threshold = failure_threshold
        self._reset_timeout = reset_timeout
        self._clock = clock
        self._state = _State.CLOSED
        self._failures = 0
        self._opened_at = 0.0

    @contextmanager
    def guard(self) -> Iterator[None]:
        """Çağrıyı devreden geçirir. Devre açıksa çağrı hiç yapılmaz."""
        if not self._allow():
            raise ServiceUnavailableError(self._service)
        try:
            yield
        except ServiceUnavailableError:
            self._record_failure()
            raise
        except BaseException:
            # Sonuç belli olmadı (ör. görev iptal edildi). Deneme isteğiyse sıradaki çağrı
            # yeni deneme olur, yoksa devre sonsuza kadar yarı açık kalırdı.
            if self._state is _State.HALF_OPEN:
                self._state = _State.OPEN
                self._opened_at = self._clock() - self._reset_timeout
            raise
        self._record_success()

    def _allow(self) -> bool:
        if self._state is _State.CLOSED:
            return True
        if self._state is _State.OPEN and self._clock() - self._opened_at >= self._reset_timeout:
            self._state = _State.HALF_OPEN
            return True
        return False

    def _record_success(self) -> None:
        if self._state is not _State.CLOSED:
            logger.warning("http_client.circuit_closed", extra={"service": self._service})
        self._state = _State.CLOSED
        self._failures = 0

    def _record_failure(self) -> None:
        self._failures += 1
        if self._state is _State.HALF_OPEN or self._failures >= self._failure_threshold:
            if self._state is _State.CLOSED:
                logger.error("http_client.circuit_opened", extra={"service": self._service})
            self._state = _State.OPEN
            self._opened_at = self._clock()
            self._failures = 0


class ServiceClient:
    """Tek bir servise giden istemci. Servis başına bir tane açılır ve paylaşılır.

    Kullanım (servisin main.py dosyasında açılır, kapanışta kapatılır):

        async with ServiceClient("billing", settings.billing_url) as billing:
            response = await billing.post("/internal/reservations", json=body)
    """

    def __init__(
        self,
        service: str,
        base_url: str,
        *,
        connect_timeout: float = CONNECT_TIMEOUT_SECONDS,
        read_timeout: float = READ_TIMEOUT_SECONDS,
        stream_read_timeout: float = STREAM_READ_TIMEOUT_SECONDS,
        retry_base_delay: float = RETRY_BASE_DELAY_SECONDS,
        failure_threshold: int = FAILURE_THRESHOLD,
        reset_timeout: float = RESET_TIMEOUT_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        transport: httpx2.AsyncBaseTransport | None = None,
        tracer: trace.Tracer | None = None,
    ) -> None:
        self.service = service
        self._breaker = _CircuitBreaker(service, failure_threshold, reset_timeout, clock)
        self._timeout = httpx2.Timeout(read_timeout, connect=connect_timeout)
        self._stream_timeout = httpx2.Timeout(stream_read_timeout, connect=connect_timeout)
        self._retry_base_delay = retry_base_delay
        self._tracer = tracer or trace.get_tracer(__name__)
        self._http = httpx2.AsyncClient(
            base_url=base_url, transport=transport, timeout=self._timeout
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    async def get(self, path: str, *, retry: bool = True) -> httpx2.Response:
        return await self.request("GET", path, retry=retry)

    async def post(self, path: str, *, json: Any = None, retry: bool = True) -> httpx2.Response:
        return await self.request("POST", path, json=json, retry=retry)

    async def request(
        self, method: str, path: str, *, json: Any = None, retry: bool = True
    ) -> httpx2.Response:
        """İsteği gönderir, geçici hatada tekrar dener. 4xx ve 500 cevapları çağırana döner."""
        with self._breaker.guard():
            return await self._request_with_retries(method, path, json=json, retry=retry)

    async def _request_with_retries(
        self, method: str, path: str, *, json: Any, retry: bool
    ) -> httpx2.Response:
        attempts = 1 + MAX_RETRIES if retry else 1
        for attempt in range(attempts):
            if attempt > 0:
                # Rastgelelik yalnızca istemcileri zamana yaymak için, güvenlikle ilgisi yok.
                delay = random.uniform(0, self._retry_base_delay * 2 ** (attempt - 1))  # noqa: S311
                await asyncio.sleep(delay)
            request = self._http.build_request(method, path, json=json)
            try:
                return await self._send(request, attempt, stream=False)
            except (httpx2.TransportError, _TransientStatusError) as error:
                last_error: Exception = error
                logger.warning(
                    "http_client.attempt_failed",
                    extra={
                        "service": self.service,
                        "method": method,
                        "path": request.url.path,
                        "attempt": attempt + 1,
                        "error": _error_type(error),
                    },
                )
        raise ServiceUnavailableError(self.service) from last_error

    @asynccontextmanager
    async def stream(
        self, method: str, path: str, *, json: Any = None
    ) -> AsyncIterator[httpx2.Response]:
        """Akan cevabı açar, hiç tekrar denemez. Akış ortasındaki ağ hatası olduğu gibi çıkar.

        Akış ikinci kez açılırsa karşı servis işi iki kez yapabilir (ör. ikinci model çağrısı).
        """
        request = self._http.build_request(method, path, json=json, timeout=self._stream_timeout)
        with self._tracer.start_as_current_span(
            f"{self.service} {method}", kind=trace.SpanKind.CLIENT
        ) as span:
            with self._breaker.guard():
                response = await self._send_in_span(span, request, attempt=0, stream=True)
            try:
                yield response
            finally:
                await response.aclose()

    async def _send(
        self, request: httpx2.Request, attempt: int, *, stream: bool
    ) -> httpx2.Response:
        with self._tracer.start_as_current_span(
            f"{self.service} {request.method}", kind=trace.SpanKind.CLIENT
        ) as span:
            return await self._send_in_span(span, request, attempt, stream=stream)

    async def _send_in_span(
        self, span: trace.Span, request: httpx2.Request, attempt: int, *, stream: bool
    ) -> httpx2.Response:
        span.set_attribute("http.request.method", request.method)
        span.set_attribute("url.path", request.url.path)
        span.set_attribute("server.address", request.url.host)
        if attempt > 0:
            span.set_attribute("http.request.resend_count", attempt)
        # traceparent bu adımı gösterir. Çağrılan servisin adımı bunun altına yerleşir.
        _propagator.inject(request.headers)
        try:
            response = await self._http.send(request, stream=stream)
        except httpx2.TransportError as error:
            _mark_failed(span, _error_type(error))
            if not stream:
                raise
            raise ServiceUnavailableError(self.service) from error
        span.set_attribute("http.response.status_code", response.status_code)
        if response.status_code >= 400:
            _mark_failed(span, str(response.status_code))
        if response.status_code in _TRANSIENT_STATUSES:
            if stream:
                await response.aclose()
                raise ServiceUnavailableError(self.service)
            raise _TransientStatusError(response.status_code)
        return response


def _error_type(error: Exception) -> str:
    if isinstance(error, _TransientStatusError):
        return str(error.args[0])
    return type(error).__name__


def _mark_failed(span: trace.Span, error_type: str) -> None:
    span.set_attribute("error.type", error_type)
    span.set_status(trace.StatusCode.ERROR)
