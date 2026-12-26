"""LiteLLM'in akan cevabındaki "data:" satırları. İki akış yolu da bunu kullanır."""

import asyncio
from collections.abc import AsyncIterator

import httpx2


class SilenceLimit:
    """Akıştan bu kadar saniye hiç bayt gelmezse beklenmez. None ise sınır yoktur.

    Baytlara bakılır, çünkü düşünen modelin satırları metin taşımaz ama model susmuş değildir.
    """

    def __init__(self, seconds: float | None) -> None:
        self.seconds = seconds

    def lift(self) -> None:
        self.seconds = None


async def sse_data(response: httpx2.Response, limit: SilenceLimit) -> AsyncIterator[bytes]:
    """Satırların içeriği. [DONE] gelince biter."""
    async for line in _lines(response, limit):
        if not line.startswith(b"data:"):
            continue
        data = line.removeprefix(b"data:").strip()
        if data == b"[DONE]":
            return
        yield data


async def _lines(response: httpx2.Response, limit: SilenceLimit) -> AsyncIterator[bytes]:
    """Cevabı yalnızca \\n ile böler.

    httpx2'nin aiter_lines'ı U+2028 gibi karakterlerde de böler. Bu karakterler cevabın
    metninde olduğu gibi geçebilir ve JSON ortadan kesilirdi.
    """
    buffer = b""
    async for part in _parts(response, limit):
        *lines, buffer = (buffer + part).split(b"\n")
        for line in lines:
            yield line
    if buffer:
        yield buffer


async def _parts(response: httpx2.Response, limit: SilenceLimit) -> AsyncIterator[bytes]:
    parts = response.aiter_bytes()
    while True:
        try:
            async with asyncio.timeout(limit.seconds):
                part = await anext(parts)
        except StopAsyncIteration:
            return
        except TimeoutError as error:
            raise httpx2.ReadTimeout("silent stream") from error
        yield part
