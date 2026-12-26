"""Susan modelin bırakılması. Süreler gerçek bir TCP sunucusuyla ölçülür.

MockTransport okuma süresini uygulamaz. Bu yüzden LiteLLM'in yerine, verilen satırları verilen
aralıklarla gönderen küçük bir sunucu açılır.
"""

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import aclosing, asynccontextmanager

import pytest

from model_service.adapters.litellm import LiteLLMGateway
from model_service.domain.completion import Finished, ProviderError, TextChunk
from model_service.domain.message import ChatMessage

pytestmark = pytest.mark.anyio

HEADERS = "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n"
THINKING = 'data: {"choices":[{"index":0,"delta":{"reasoning_content":"hm"}}]}\n\n'
TEXT = 'data: {"choices":[{"index":0,"delta":{"content":"Selam"}}]}\n\n'
END = 'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}\n\n'
CREATED = 'data: {"type":"response.created","response":{}}\n\n'
SEARCHING = 'data: {"type":"response.web_search_call.in_progress"}\n\n'
SEARCH_END = 'data: {"type":"response.completed","response":{}}\n\n'
# Birinci süre sırada yedek varken, ikincisi geçerli olan genel sınır.
FIRST, LONG = 0.3, 2.0
HANG = 30.0

type Script = Sequence[str | float]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class Server:
    def __init__(self, script: Script) -> None:
        self._script = script
        self.requests = 0
        self.dropped = asyncio.Event()

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.requests += 1
        await reader.readuntil(b"\r\n\r\n")
        gone = asyncio.create_task(self._watch(reader))
        try:
            for step in self._script:
                if isinstance(step, float):
                    await asyncio.wait({gone}, timeout=step)
                    if gone.done():
                        return
                else:
                    writer.write(step.encode())
                    await writer.drain()
        finally:
            gone.cancel()
            writer.close()

    async def _watch(self, reader: asyncio.StreamReader) -> None:
        # Gövde okunur, sonra istemcinin bağlantıyı kapatması beklenir.
        while await reader.read(65_536):
            pass
        self.dropped.set()


@asynccontextmanager
async def _serving(*script: str | float) -> AsyncIterator[tuple[LiteLLMGateway, Server]]:
    fake = Server(script)
    server = await asyncio.start_server(fake.handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    gateway = LiteLLMGateway(f"http://127.0.0.1:{port}", "sk-test", silence_timeout=LONG)
    try:
        yield gateway, fake
    finally:
        await gateway.aclose()
        server.close()


async def _ask(
    gateway: LiteLLMGateway, first: float | None, *, search: bool = False
) -> list[object]:
    stream = gateway.stream(
        "m", "", [ChatMessage("user", "Selam")], 10, None, 2 if search else 0, False, first
    )
    async with asyncio.timeout(10), aclosing(stream):
        return [part async for part in stream]


@pytest.mark.parametrize(
    ("script", "search"),
    [
        ([HANG], False),
        ([HEADERS, HANG], False),
        ([HEADERS, THINKING, HANG], False),
        ([HEADERS, CREATED, HANG], True),
    ],
    ids=["baslik_yok", "satir_yok", "dusunurken", "aramada"],
)
async def test_ilk_metinden_once_susan_model_kisa_surede_birakilir(
    script: list[str | float], search: bool
) -> None:
    async with _serving(*script) as (gateway, server):
        started = asyncio.get_running_loop().time()
        with pytest.raises(ProviderError) as raised:
            await _ask(gateway, FIRST, search=search)

        assert asyncio.get_running_loop().time() - started < LONG
        assert (raised.value.kind, raised.value.may_be_billed) == ("interrupted", True)
        async with asyncio.timeout(2):
            await server.dropped.wait()


async def test_dusunurken_satir_gonderen_model_susmus_sayilmaz() -> None:
    thinking: list[str | float] = [THINKING, 0.15]
    async with _serving(HEADERS, *thinking * 4, TEXT, END) as (gateway, _):
        parts = await _ask(gateway, FIRST)

    assert parts == [TextChunk("Selam"), Finished("stop", None)]


@pytest.mark.parametrize(
    ("script", "search"),
    [
        ([HEADERS, TEXT, 0.6, END], False),
        ([HEADERS, CREATED, SEARCHING, 0.6, SEARCH_END], True),
    ],
    ids=["metin", "arama"],
)
async def test_cevap_basladiktan_sonra_uzun_sinir_gecerlidir(
    script: list[str | float], search: bool
) -> None:
    async with _serving(*script) as (gateway, _):
        parts = await _ask(gateway, FIRST, search=search)

    assert parts[-1] == Finished("stop", None)


async def test_sirada_model_yoksa_uzun_sinir_gecerlidir() -> None:
    async with _serving(0.6, HEADERS, TEXT, END) as (gateway, _):
        assert len(await _ask(gateway, None)) == 2


async def test_cagiranin_suresi_dolunca_model_susmus_sayilmaz() -> None:
    async with _serving(HEADERS, CREATED, HANG) as (gateway, _):
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.1):
                await _ask(gateway, FIRST, search=True)


@pytest.mark.parametrize("script", [[HANG], [HEADERS, CREATED, HANG]], ids=["baslik", "govde"])
async def test_ust_uste_susan_modele_bir_sure_istek_gitmez(script: list[str | float]) -> None:
    async with _serving(*script) as (gateway, server):
        for _ in range(5):
            with pytest.raises(ProviderError):
                await _ask(gateway, 0.05, search=True)

        with pytest.raises(ProviderError) as raised:
            await _ask(gateway, 0.05, search=True)

    assert (raised.value.kind, server.requests) == ("circuit_open", 5)
