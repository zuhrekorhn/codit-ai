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
- Karşıdaki bir geçitse (ör. LiteLLM) 502, 503 ve 504 arkasındaki servisin hatası olabilir.
  Böyle bir istemci transient_statuses=frozenset() ile açılır. O zaman bu kodlar da kesin
  cevap sayılıp çağırana döner, devreyi yalnızca ağ hatası ve zaman aşımı açar.
- auth verilirse her istek servis token'ını taşır (README, 5. bölüm). Token Keycloak'tan
  client credentials ile alınır ve süresi dolmadan 30 saniye öncesine kadar saklanır. Çağrı
  401 alırsa token yenilenir ve istek bir kez daha gönderilir. 401'de karşı servis işi hiç
  başlatmamıştır, bu yüzden bu tekrar akan cevapta ve retry=False ile de yapılır.
  Yenilenemeyen sabit bir anahtar reddedilirse istek tekrarlanmaz.
- Her deneme kendi CLIENT adımını (span) açar ve traceparent başlığıyla izi sürdürür.
  Log'a ve ize istek ya da cevap gövdesi yazılmaz.
"""

import asyncio
import enum
import logging
import random
import time
from collections.abc import AsyncIterator, Callable, Collection, Iterator, Mapping
from contextlib import asynccontextmanager, contextmanager
from types import TracebackType
from typing import Any, Protocol, Self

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
# Akan her cevap bir bağlantıyı dakikalarca tutabilir. httpx2'nin varsayılanı olan 100 bağlantı
# dolunca sağlam servis de çökmüş sayılırdı. İş sınırını çağıran servis koyar (chat: 200 cevap).
MAX_CONNECTIONS = 1000
# Tekrardan önceki bekleme: n. tekrarda 0 ile base * 2^(n-1) arasında rastgele bir süre.
RETRY_BASE_DELAY_SECONDS = 0.2
# Devre üst üste bu kadar başarısız çağrıdan sonra açılır ve bu kadar saniye açık kalır.
FAILURE_THRESHOLD = 5
RESET_TIMEOUT_SECONDS = 30.0
# Keycloak'ın token ucu ve token'ın süresi dolmadan ne kadar önce yenileneceği.
TOKEN_PATH = "/realms/codit/protocol/openid-connect/token"  # noqa: S105 (adres, sır değil)
TOKEN_REFRESH_MARGIN_SECONDS = 30.0

# Servisin şu an cevap veremediğini söyleyen durum kodları.
TRANSIENT_STATUSES = frozenset({502, 503, 504})


class ServiceUnavailableError(Exception):
    """Çağrılan servis cevap veremedi: ağ hatası, zaman aşımı ya da 502/503/504."""

    def __init__(self, service: str) -> None:
        super().__init__(f"{service} is unavailable")
        self.service = service


class CircuitOpenError(ServiceUnavailableError):
    """Devre açık olduğu için istek hiç gönderilmedi."""


class _TransientStatusError(Exception):
    """Denemenin geçici bir durum koduyla bittiğini bildirir. Dışarı çıkmaz."""


class ServiceTokenError(Exception):
    """Keycloak servis token'ı vermedi (ör. istemcinin sırrı yanlış). Ayar hatasıdır."""


class TokenSource(Protocol):
    """İsteklere eklenecek token'ı verir. ServiceTokenProvider bunun gerçek halidir."""

    async def token(self) -> str: ...

    def invalidate(self, token: str) -> bool:
        """Reddedilen token'ı atar. Yenisi alınabiliyorsa True döner, istek tekrar denenir."""
        ...


class _State(enum.Enum):
    CLOSED = "closed"  # istekler gider
    OPEN = "open"  # istek gönderilmez, süre dolunca bir deneme yapılır
    HALF_OPEN = "half_open"  # deneme isteği sürüyor, diğer istekler gönderilmez


class FirstData:
    """Akan cevabın ilk işe yarar verisi geldi mi? Bunu yalnızca cevabı okuyan bilir.

    stream'e verilirse devre başlıklara değil buna bakar. Bağlantıyı açıp susan servis böylece
    ayakta sayılmaz.
    """

    def __init__(self) -> None:
        self._call: _Call | None = None

    def bind(self, call: "_Call") -> None:
        self._call = call

    def arrived(self) -> None:
        if self._call is not None:
            self._call.succeeded()


class _Call:
    """Devreden geçen tek bir çağrı. İlk bildirilen sonuç geçerlidir."""

    def __init__(self, breaker: "_CircuitBreaker") -> None:
        self._breaker = breaker
        self._settled = False

    def succeeded(self) -> None:
        self._settle(self._breaker.record_success)

    def failed(self) -> None:
        self._settle(self._breaker.record_failure)

    def abandoned(self) -> None:
        self._settle(self._breaker.record_unknown)

    def _settle(self, record: Callable[[], None]) -> None:
        if not self._settled:
            self._settled = True
            record()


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
    def guard(self) -> Iterator[_Call]:
        """Çağrıyı devreden geçirir. Devre açıksa çağrı hiç yapılmaz.

        İçerideki kod sonucu daha erken bildirebilir, o zaman çıkıştaki sonuca bakılmaz.
        """
        if not self._allow():
            raise CircuitOpenError(self._service)
        call = _Call(self)
        try:
            yield call
        except ServiceUnavailableError:
            call.failed()
            raise
        except BaseException:
            call.abandoned()
            raise
        call.succeeded()

    def _allow(self) -> bool:
        if self._state is _State.CLOSED:
            return True
        if self._state is _State.OPEN and self._clock() - self._opened_at >= self._reset_timeout:
            self._state = _State.HALF_OPEN
            return True
        return False

    def record_unknown(self) -> None:
        """Sonuç belli olmadı (ör. görev iptal edildi).

        Deneme isteğiyse sıradaki çağrı yeni deneme olur, yoksa devre sonsuza kadar yarı açık
        kalırdı.
        """
        if self._state is _State.HALF_OPEN:
            self._state = _State.OPEN
            self._opened_at = self._clock() - self._reset_timeout

    def record_success(self) -> None:
        if self._state is not _State.CLOSED:
            logger.warning("http_client.circuit_closed", extra={"service": self._service})
        self._state = _State.CLOSED
        self._failures = 0

    def record_failure(self) -> None:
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
        transient_statuses: Collection[int] = TRANSIENT_STATUSES,
        clock: Callable[[], float] = time.monotonic,
        auth: TokenSource | None = None,
        transport: httpx2.AsyncBaseTransport | None = None,
        tracer: trace.Tracer | None = None,
    ) -> None:
        self.service = service
        self._breaker = _CircuitBreaker(service, failure_threshold, reset_timeout, clock)
        self._transient_statuses = transient_statuses
        self._auth = auth
        self._timeout = httpx2.Timeout(read_timeout, connect=connect_timeout)
        self._stream_timeout = httpx2.Timeout(stream_read_timeout, connect=connect_timeout)
        self._retry_base_delay = retry_base_delay
        self._tracer = tracer or trace.get_tracer(__name__)
        self._http = httpx2.AsyncClient(
            base_url=base_url,
            transport=transport,
            timeout=self._timeout,
            limits=httpx2.Limits(max_connections=MAX_CONNECTIONS, max_keepalive_connections=20),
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

    async def post(
        self,
        path: str,
        *,
        json: Any = None,
        data: Mapping[str, str] | None = None,
        retry: bool = True,
    ) -> httpx2.Response:
        return await self.request("POST", path, json=json, data=data, retry=retry)

    async def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        data: Mapping[str, str] | None = None,
        retry: bool = True,
    ) -> httpx2.Response:
        """İsteği gönderir, geçici hatada tekrar dener. 4xx ve 500 cevapları çağırana döner.

        data, form olarak gönderilecek alanlardır (ör. Keycloak'ın token ucu).
        """
        # Token devrenin dışında alınır. Keycloak çökerse hedef servisin devresi açılmaz.
        token = await self._token()
        with self._breaker.guard():
            response = await self._request_with_retries(method, path, json, data, retry, token)
        if not self._rejected(response, token):
            return response
        token = await self._token()
        with self._breaker.guard():
            return await self._request_with_retries(method, path, json, data, retry, token)

    async def _token(self) -> str | None:
        return None if self._auth is None else await self._auth.token()

    def _rejected(self, response: httpx2.Response, token: str | None) -> bool:
        """Token reddedildiyse onu atar. Yenisi alınabiliyorsa True döner, çağıran tekrar dener."""
        if response.status_code != 401 or token is None or self._auth is None:
            return False
        logger.warning("http_client.token_rejected", extra={"service": self.service})
        return self._auth.invalidate(token)

    def _build(
        self,
        method: str,
        path: str,
        json: Any,
        data: Mapping[str, str] | None,
        token: str | None,
        timeout: httpx2.Timeout | None = None,
    ) -> httpx2.Request:
        headers = {} if token is None else {"Authorization": f"Bearer {token}"}
        return self._http.build_request(
            method, path, json=json, data=data, headers=headers, timeout=timeout or self._timeout
        )

    async def _request_with_retries(
        self,
        method: str,
        path: str,
        json: Any,
        data: Mapping[str, str] | None,
        retry: bool,
        token: str | None,
    ) -> httpx2.Response:
        attempts = 1 + MAX_RETRIES if retry else 1
        for attempt in range(attempts):
            if attempt > 0:
                # Rastgelelik yalnızca istemcileri zamana yaymak için, güvenlikle ilgisi yok.
                delay = random.uniform(0, self._retry_base_delay * 2 ** (attempt - 1))  # noqa: S311
                await asyncio.sleep(delay)
            request = self._build(method, path, json, data, token)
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
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        open_timeout: float | None = None,
        first_data: FirstData | None = None,
    ) -> AsyncIterator[httpx2.Response]:
        """Akan cevabı açar, hiç tekrar denemez. Akış ortasındaki ağ hatası olduğu gibi çıkar.

        open_timeout verilirse başlıklar bu sürede gelmelidir. Verilmezse stream_read_timeout
        geçerlidir. Akışın geri kalanı ikisinde de stream_read_timeout ile okunur.

        first_data verilirse ilk veri bildirilmeden kopan akış da devrede hata sayılır.

        Akış ikinci kez açılırsa karşı servis işi iki kez yapabilir (ör. ikinci model çağrısı).
        Tek istisna 401'dir: token yenilenir ve akış bir kez daha açılır.
        """
        token = await self._token()
        options = (open_timeout, first_data)
        async with self._stream_once(method, path, json, token, *options) as response:
            if not self._rejected(response, token):
                yield response
                return
        token = await self._token()
        async with self._stream_once(method, path, json, token, *options) as response:
            yield response

    @asynccontextmanager
    async def _stream_once(
        self,
        method: str,
        path: str,
        json: Any,
        token: str | None,
        open_timeout: float | None,
        first_data: FirstData | None,
    ) -> AsyncIterator[httpx2.Response]:
        request = self._build(method, path, json, None, token, timeout=self._stream_timeout)
        with (
            self._tracer.start_as_current_span(
                f"{self.service} {method}", kind=trace.SpanKind.CLIENT
            ) as span,
            self._breaker.guard() as call,
        ):
            response = await self._send_in_span(
                span, request, attempt=0, stream=True, open_timeout=open_timeout
            )
            if first_data is None or response.status_code >= 400:
                call.succeeded()
            else:
                first_data.bind(call)
            try:
                yield response
            except httpx2.TransportError:
                call.failed()
                raise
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
        self,
        span: trace.Span,
        request: httpx2.Request,
        attempt: int,
        *,
        stream: bool,
        open_timeout: float | None = None,
    ) -> httpx2.Response:
        span.set_attribute("http.request.method", request.method)
        span.set_attribute("url.path", request.url.path)
        span.set_attribute("server.address", request.url.host)
        if attempt > 0:
            span.set_attribute("http.request.resend_count", attempt)
        # traceparent bu adımı gösterir. Çağrılan servisin adımı bunun altına yerleşir.
        _propagator.inject(request.headers)
        try:
            response = await self._send_within(open_timeout, request, stream=stream)
        except httpx2.TransportError as error:
            _mark_failed(span, _error_type(error))
            if not stream:
                raise
            raise ServiceUnavailableError(self.service) from error
        span.set_attribute("http.response.status_code", response.status_code)
        if response.status_code >= 400:
            _mark_failed(span, str(response.status_code))
        if response.status_code in self._transient_statuses:
            if stream:
                await response.aclose()
                raise ServiceUnavailableError(self.service)
            raise _TransientStatusError(response.status_code)
        return response

    async def _send_within(
        self, seconds: float | None, request: httpx2.Request, *, stream: bool
    ) -> httpx2.Response:
        try:
            async with asyncio.timeout(seconds):
                return await self._http.send(request, stream=stream)
        except TimeoutError as error:
            # httpx2'nin okuma süresi akış ortasında değiştirilemiyor, bu yüzden ayrı ölçülür.
            raise httpx2.ReadTimeout("no response headers", request=request) from error


def _error_type(error: Exception) -> str:
    if isinstance(error, _TransientStatusError):
        return str(error.args[0])
    return type(error).__name__


def _mark_failed(span: trace.Span, error_type: str) -> None:
    span.set_attribute("error.type", error_type)
    span.set_status(trace.StatusCode.ERROR)


class ServiceTokenProvider:
    """Servis token'ını Keycloak'tan client credentials ile alır ve saklar.

    Kullanım (servisin main.py dosyasında):

        keycloak = ServiceClient("keycloak", settings.keycloak_url)
        token = ServiceTokenProvider(
            keycloak, client_id="chat", client_secret=settings.keycloak_client_secret
        )
        billing = ServiceClient("billing", settings.billing_url, auth=token)

    Keycloak'a da ServiceClient ile gidilir. Token isteği de zaman aşımı, tekrar deneme ve
    devre kesici kurallarına uyar. Keycloak cevap veremezse ServiceUnavailableError çıkar.
    """

    def __init__(
        self,
        keycloak: ServiceClient,
        *,
        client_id: str,
        client_secret: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._keycloak = keycloak
        self._client_id = client_id
        self._client_secret = client_secret
        self._clock = clock
        self._token: str | None = None
        self._expires_at = 0.0
        # Token aynı anda birçok istek için bittiyse Keycloak'a tek istek gitsin.
        self._lock = asyncio.Lock()

    async def token(self) -> str:
        token = self._current()
        if token is not None:
            return token
        async with self._lock:
            token = self._current()
            if token is None:
                token = await self._fetch()
            return token

    def invalidate(self, token: str) -> bool:
        """Reddedilen token'ı atar. Bu arada yenisi alındıysa ona dokunmaz."""
        if self._token == token:
            self._token = None
        return True

    def _current(self) -> str | None:
        if self._token is not None and self._clock() < self._expires_at:
            return self._token
        return None

    async def _fetch(self) -> str:
        response = await self._keycloak.post(
            TOKEN_PATH,
            data={
                "grant_type": "client_credentials",
                "client_id": self._client_id,
                "client_secret": self._client_secret,
            },
        )
        if response.status_code != 200:
            # Sır yanlış ya da istemci kapalı. Mesaja sır ve cevap gövdesi yazılmaz.
            raise ServiceTokenError(
                f"keycloak refused a token for {self._client_id}: {response.status_code}"
            )
        body = response.json()
        token = str(body["access_token"])
        expires_in = float(body["expires_in"])
        # Kısa ömürlü bir token'da pay, ömrünün yarısını geçmez.
        lifetime = max(expires_in - TOKEN_REFRESH_MARGIN_SECONDS, expires_in / 2)
        self._token = token
        self._expires_at = self._clock() + lifetime
        return token
