"""LiteLLM'in akan cevabındaki "data:" satırları. İki akış yolu da bunu kullanır."""

from collections.abc import AsyncIterator

import httpx2


async def sse_data(response: httpx2.Response) -> AsyncIterator[bytes]:
    """Satırların içeriği. [DONE] gelince biter."""
    async for line in _lines(response):
        if not line.startswith(b"data:"):
            continue
        data = line.removeprefix(b"data:").strip()
        if data == b"[DONE]":
            return
        yield data


async def _lines(response: httpx2.Response) -> AsyncIterator[bytes]:
    """Cevabı yalnızca \\n ile böler.

    httpx2'nin aiter_lines'ı U+2028 gibi karakterlerde de böler. Bu karakterler cevabın
    metninde olduğu gibi geçebilir ve JSON ortadan kesilirdi.
    """
    buffer = b""
    async for part in response.aiter_bytes():
        *lines, buffer = (buffer + part).split(b"\n")
        for line in lines:
            yield line
    if buffer:
        yield buffer
