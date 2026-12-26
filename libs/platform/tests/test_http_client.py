"""Servisler arası HTTP istemcisi: zaman aşımı, en fazla 2 tekrar, akan cevap, izleme.

Testlerin çoğu ağı httpx2.MockTransport ile taklit eder: istemcinin gönderdiği her istek
bir fonksiyona gelir ve fonksiyon cevabı ya da ağ hatasını seçer. Zaman aşımı testi ise
gerçek bir TCP sunucusuna gider. Bu sunucu bağlantıyı kabul eder ama hiç cevap vermez.
"""

import asyncio
from collections.abc import AsyncIterator, Callable, Coroutine

import httpx2
import pytest
from codit_platform.http_client import (
    CircuitOpenError,
    FirstData,
    ServiceClient,
    ServiceUnavailableError,
)
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

pytestmark = pytest.mark.anyio

# MockTransport hem normal hem async fonksiyon kabul eder.
Handler = (
    Callable[[httpx2.Request], httpx2.Response]
    | Callable[[httpx2.Request], Coroutine[None, None, httpx2.Response]]
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class Billing:
    """Sahte billing servisi. Sırayla verilecek cevapları alır, gelen istekleri saklar.

    Cevap bir sayıysa o durum koduyla cevap döner, bir istisnaysa ağ hatası olur.
    """

    def __init__(self, *answers: int | Exception) -> None:
        self.answers = list(answers)
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return httpx2.Response(answer, json={"status": answer})


def _client(handler: Handler, **options: object) -> ServiceClient:
    return ServiceClient(
        "billing",
        "http://billing:8000",
        transport=httpx2.MockTransport(handler),
        retry_base_delay=0,
        **options,  # type: ignore[arg-type]
    )


async def test_basarili_cevap_oldugu_gibi_doner() -> None:
    billing = Billing(201)
    async with _client(billing) as client:
        response = await client.post("/internal/reservations", json={"ref_id": "m-1"})

    assert response.status_code == 201
    assert billing.requests[0].url == "http://billing:8000/internal/reservations"
    assert billing.requests[0].content == b'{"ref_id":"m-1"}'


@pytest.mark.parametrize("status", [502, 503, 504])
async def test_gecici_hata_en_fazla_iki_kez_tekrar_denenir(status: int) -> None:
    billing = Billing(status, status, 200)
    async with _client(billing) as client:
        response = await client.get("/internal/reservations/r-1")

    assert response.status_code == 200
    assert len(billing.requests) == 3


async def test_uc_denemede_de_gecici_hata_gelirse_servis_yok_sayilir() -> None:
    billing = Billing(503, 503, 503, 200)
    async with _client(billing) as client:
        with pytest.raises(ServiceUnavailableError) as error:
            await client.get("/internal/reservations/r-1")

    assert len(billing.requests) == 3
    assert error.value.service == "billing"


@pytest.mark.parametrize(
    "failure",
    [
        httpx2.ConnectError("bağlantı reddedildi"),
        httpx2.ConnectTimeout("bağlanamadı"),
        httpx2.ReadTimeout("cevap gelmedi"),
        httpx2.RemoteProtocolError("bağlantı yarıda kapandı"),
    ],
)
async def test_ag_hatasi_tekrar_denenir(failure: Exception) -> None:
    billing = Billing(failure, 200)
    async with _client(billing) as client:
        response = await client.get("/internal/reservations/r-1")

    assert response.status_code == 200
    assert len(billing.requests) == 2


async def test_ag_hatasi_surerse_servis_yok_sayilir() -> None:
    failure = httpx2.ConnectError("bağlantı reddedildi")
    billing = Billing(failure, failure, failure)
    async with _client(billing) as client:
        with pytest.raises(ServiceUnavailableError):
            await client.get("/internal/reservations/r-1")

    assert len(billing.requests) == 3


@pytest.mark.parametrize("status", [400, 404, 409, 422, 429, 500])
async def test_kesin_cevap_tekrar_denenmez(status: int) -> None:
    # account'un 429 trial_exhausted cevabı kesin bir "hayır"dır (account.yaml). 500 bir
    # kod hatasıdır, tekrar denemek aynı sonucu verir.
    billing = Billing(status, 200)
    async with _client(billing) as client:
        response = await client.post("/internal/reservations", json={})

    assert response.status_code == status
    assert len(billing.requests) == 1


async def test_tekrar_kapatilan_istek_bir_kez_gider() -> None:
    # model'in /internal/completions ucu tekrar denenmez (model.yaml).
    billing = Billing(503, 200)
    async with _client(billing) as client:
        with pytest.raises(ServiceUnavailableError):
            await client.post("/internal/completions", json={}, retry=False)

    assert len(billing.requests) == 1


async def test_cevap_vermeyen_sunucuda_istek_sure_sinirinda_kesilir() -> None:
    # Gerçek bir sunucu: bağlantıyı kabul eder, isteği okur ama hiç cevap vermez.
    async def silent(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read(1024)
        await asyncio.sleep(10)
        writer.close()

    server = await asyncio.start_server(silent, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    loop = asyncio.get_running_loop()
    try:
        async with ServiceClient(
            "billing", f"http://127.0.0.1:{port}", read_timeout=0.2, retry_base_delay=0
        ) as client:
            started = loop.time()
            with pytest.raises(ServiceUnavailableError):
                await client.get("/internal/reservations/r-1")
            elapsed = loop.time() - started
    finally:
        server.close()

    # Üç deneme, her biri 0,2 saniye. Süre sınırı olmasaydı istek 10 saniye beklerdi.
    assert 0.6 <= elapsed < 2


async def _collect(response: httpx2.Response) -> bytes:
    return b"".join([chunk async for chunk in response.aiter_bytes()])


async def test_akan_cevap_parca_parca_okunur() -> None:
    async def body() -> AsyncIterator[bytes]:
        yield b"event: delta\n\n"
        yield b"event: done\n\n"

    def model(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=body())

    async with (
        _client(model) as client,
        client.stream("POST", "/internal/completions", json={}) as response,
    ):
        content = await _collect(response)

    assert response.status_code == 200
    assert content == b"event: delta\n\nevent: done\n\n"


async def test_yuzden_fazla_akan_cevap_ayni_anda_acik_kalabilir() -> None:
    """httpx2 kendi haline bırakılırsa 100 bağlantıdan sonrasını bekletir ve hata verir."""

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n")
        await writer.drain()
        # Akış açık kalır, istemci kapatınca biter.
        await reader.read()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0, backlog=200)
    port = server.sockets[0].getsockname()[1]
    opened, all_open = 0, asyncio.Event()

    async def hold(client: ServiceClient) -> None:
        nonlocal opened
        async with client.stream("POST", "/internal/completions"):
            opened += 1
            if opened == 120:
                all_open.set()
            await all_open.wait()

    async with server, ServiceClient("model", f"http://127.0.0.1:{port}") as client:
        async with asyncio.timeout(20):
            await asyncio.gather(*(hold(client) for _ in range(120)))

    assert opened == 120


async def test_akan_cevap_tekrar_denenmez() -> None:
    # Akış ikinci kez açılsaydı model ikinci bir cevap üretirdi.
    model = Billing(503, 200)
    async with _client(model) as client:
        with pytest.raises(ServiceUnavailableError):
            async with client.stream("POST", "/internal/completions", json={}):
                pass

    assert len(model.requests) == 1


async def test_her_deneme_izi_surdurur_ve_kendi_adimini_acar() -> None:
    provider = TracerProvider()
    spans = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(spans))
    tracer = provider.get_tracer("test")
    billing = Billing(503, 200)

    async with _client(billing, tracer=tracer) as client:
        with tracer.start_as_current_span("chat send_message") as parent:
            await client.get("/internal/reservations/r-1")

    attempts = [s for s in spans.get_finished_spans() if s.kind == trace.SpanKind.CLIENT]
    trace_id = f"{parent.get_span_context().trace_id:032x}"
    assert [s.name for s in attempts] == ["billing GET", "billing GET"]
    assert [s.attributes.get("http.request.resend_count") for s in attempts] == [None, 1]
    assert [s.attributes["http.response.status_code"] for s in attempts] == [503, 200]
    for request, span in zip(billing.requests, attempts, strict=True):
        # traceparent: sürüm-iz kimliği-adım kimliği-bayraklar. Çağrılan servis bu
        # denemenin adımının altına yerleşir.
        _, sent_trace_id, sent_span_id, _ = request.headers["traceparent"].split("-")
        assert sent_trace_id == trace_id
        assert sent_span_id == f"{span.context.span_id:016x}"


# Devre kesici. Saat dışarıdan verilir, testler 30 saniye beklemez.


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Service:
    """Sahte servis. Her isteğe o anki durum koduyla cevap verir, gelen istekleri sayar."""

    def __init__(self, status: int) -> None:
        self.status = status
        self.requests = 0

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests += 1
        return httpx2.Response(self.status)


async def _fail(client: ServiceClient, times: int) -> None:
    for _ in range(times):
        with pytest.raises(ServiceUnavailableError):
            await client.get("/internal/reservations/r-1")


async def test_ust_uste_bes_basarisiz_cagridan_sonra_istek_gonderilmez() -> None:
    billing = Service(503)
    async with _client(billing, clock=Clock()) as client:
        await _fail(client, 5)
        # Her çağrı üç deneme yaptı. Tekrarları olan bir çağrı tek bir hata sayılır.
        assert billing.requests == 15

        await _fail(client, 1)

    assert billing.requests == 15


async def test_kesin_cevaplar_devreyi_acmaz() -> None:
    # 4xx ve 500 servisin ayakta olduğunu gösterir.
    billing = Service(500)
    async with _client(billing, clock=Clock()) as client:
        for _ in range(6):
            await client.get("/internal/reservations/r-1")

    assert billing.requests == 6


async def test_basarili_cagri_hata_sayacini_sifirlar() -> None:
    billing = Service(503)
    async with _client(billing, clock=Clock()) as client:
        await _fail(client, 4)
        billing.status = 200
        await client.get("/internal/reservations/r-1")
        billing.status = 503
        await _fail(client, 4)
        sent = billing.requests

        await _fail(client, 1)

    assert billing.requests == sent + 3


async def test_bekleme_bitince_deneme_istegi_basariliysa_devre_kapanir() -> None:
    billing = Service(503)
    clock = Clock()
    async with _client(billing, clock=clock) as client:
        await _fail(client, 5)
        billing.status = 200
        clock.now += 29.9
        await _fail(client, 1)

        clock.now += 0.1
        first = await client.get("/internal/reservations/r-1")
        second = await client.get("/internal/reservations/r-1")

    assert first.status_code == second.status_code == 200
    assert billing.requests == 15 + 2


async def test_deneme_istegi_basarisizsa_devre_otuz_saniye_daha_acik_kalir() -> None:
    billing = Service(503)
    clock = Clock()
    async with _client(billing, clock=clock) as client:
        await _fail(client, 5)
        clock.now += 30
        await _fail(client, 1)
        assert billing.requests == 15 + 3

        clock.now += 29.9
        await _fail(client, 1)
        assert billing.requests == 15 + 3

        clock.now += 0.1
        billing.status = 200
        await client.get("/internal/reservations/r-1")

    assert billing.requests == 15 + 3 + 1


async def test_deneme_istegi_surerken_diger_istekler_gonderilmez() -> None:
    clock = Clock()
    release = asyncio.Event()
    statuses = iter([503] * 15)
    requests = 0

    async def billing(request: httpx2.Request) -> httpx2.Response:
        nonlocal requests
        requests += 1
        status = next(statuses, None)
        if status is None:
            await release.wait()
            return httpx2.Response(200)
        return httpx2.Response(status)

    async with _client(billing, clock=clock) as client:
        await _fail(client, 5)
        clock.now += 30
        trial = asyncio.create_task(client.get("/internal/reservations/r-1"))
        await asyncio.sleep(0)
        await _fail(client, 1)
        release.set()
        response = await trial

    assert response.status_code == 200
    assert requests == 15 + 1


async def test_yarida_kesilen_deneme_istegi_devreyi_kilitlemez() -> None:
    # Deneme isteğini gönderen görev iptal edilirse sonraki çağrı yeni deneme olur.
    clock = Clock()
    mode = "down"

    async def billing(request: httpx2.Request) -> httpx2.Response:
        if mode == "hang":
            await asyncio.sleep(10)
        return httpx2.Response(503 if mode == "down" else 200)

    async with _client(billing, clock=clock) as client:
        await _fail(client, 5)
        clock.now += 30
        mode = "hang"
        trial = asyncio.create_task(client.get("/internal/reservations/r-1"))
        await asyncio.sleep(0)
        trial.cancel()
        with pytest.raises(asyncio.CancelledError):
            await trial

        mode = "up"
        response = await client.get("/internal/reservations/r-1")

    assert response.status_code == 200


async def test_akan_cevabin_acilamamasi_da_hata_sayilir() -> None:
    model = Service(503)
    async with _client(model, clock=Clock()) as client:
        for _ in range(5):
            with pytest.raises(ServiceUnavailableError):
                async with client.stream("POST", "/internal/completions", json={}):
                    pass

        await _fail(client, 1)

    assert model.requests == 5


class Silent(httpx2.AsyncByteStream):
    """Başlıkları gelen, sonra susan akış."""

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b"basladi"
        raise httpx2.ReadTimeout("silent")


async def _read_silent(client: ServiceClient, first_data: FirstData | None, *, tell: bool) -> None:
    async def read() -> None:
        async with client.stream("POST", "/answers", json={}, first_data=first_data) as response:
            async for _ in response.aiter_bytes():
                if first_data is not None and tell:
                    first_data.arrived()

    with pytest.raises(httpx2.ReadTimeout):
        await read()


async def test_ilk_veriden_once_susan_akis_devreyi_acar() -> None:
    async with _client(lambda _: httpx2.Response(200, stream=Silent()), clock=Clock()) as client:
        for _ in range(5):
            await _read_silent(client, FirstData(), tell=False)

        with pytest.raises(CircuitOpenError):
            async with client.stream("POST", "/answers", json={}):
                pass


@pytest.mark.parametrize("tell", [True, False], ids=["veri_geldi", "sorulmadi"])
async def test_veri_geldikten_sonra_kopan_akis_devreyi_acmaz(tell: bool) -> None:
    async with _client(lambda _: httpx2.Response(200, stream=Silent()), clock=Clock()) as client:
        for _ in range(6):
            await _read_silent(client, FirstData() if tell else None, tell=tell)


async def test_ilk_veri_gelince_devre_akis_bitmeden_kapanir() -> None:
    clock = Clock()
    model = Service(503)
    async with _client(model, clock=clock) as client:
        await _fail(client, 5)
        clock.now += 30
        model.status = 200
        first_data = FirstData()
        async with client.stream("POST", "/answers", json={}, first_data=first_data):
            with pytest.raises(CircuitOpenError):
                await client.get("/internal/reservations/r-1")
            first_data.arrived()

            assert (await client.get("/internal/reservations/r-1")).status_code == 200


async def test_basliklar_acilis_suresinde_gelmezse_hata_devrede_sayilir() -> None:
    async def slow(_: httpx2.Request) -> httpx2.Response:
        await asyncio.sleep(5)
        return httpx2.Response(200)

    async with _client(slow, clock=Clock()) as client:
        for _ in range(5):
            with pytest.raises(ServiceUnavailableError) as raised:
                async with client.stream("POST", "/answers", json={}, open_timeout=0.01):
                    pass
            assert isinstance(raised.value.__cause__, httpx2.ReadTimeout)

        with pytest.raises(CircuitOpenError):
            async with client.stream("POST", "/answers", json={}):
                pass


async def test_gecidin_arkasindaki_hata_devreyi_acmaz() -> None:
    """Karşıdaki bir geçitse 503 onun değil arkasındaki servisin hatası olabilir."""
    gateway = Service(503)
    async with _client(gateway, clock=Clock(), transient_statuses=frozenset()) as client:
        for _ in range(6):
            async with client.stream("POST", "/answers", json={}) as response:
                assert response.status_code == 503

    assert gateway.requests == 6


async def test_acik_devre_ag_hatasindan_ayirt_edilir() -> None:
    async with _client(Service(503), clock=Clock()) as client:
        with pytest.raises(ServiceUnavailableError) as first:
            await client.get("/internal/reservations/r-1")
        await _fail(client, 4)

        with pytest.raises(CircuitOpenError):
            await client.get("/internal/reservations/r-1")

    assert not isinstance(first.value, CircuitOpenError)
