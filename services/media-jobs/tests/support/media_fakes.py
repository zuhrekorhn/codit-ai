"""Testlerin sahte görsel sağlayıcısı (ports/image_provider.py).

Servisin kendisi görseli LiteLLM'den ister. Yerelde LiteLLM'in sahte modelleri vardır
(infra/litellm/config.yaml). Bu sınıf yalnızca testler içindir ve imaja girmez (.dockerignore).
Kök pyproject.toml'daki pythonpath sayesinde testler onu media_fakes adıyla alır.
"""

import asyncio
import functools
import struct
import uuid
import zlib
from typing import Literal

from media_jobs_service.ports.image_provider import (
    ImageProviderError,
    ImageRejectedError,
    ImageRequest,
    ImageResult,
)

FakeBehavior = Literal["ok", "no_usage", "reject", "error", "slow", "hang"]

# Görselin token sayısı, infra/fake-provider/server.py'deki tabloyla aynı (gpt-image-1).
IMAGE_TOKENS = {
    ("1024x1024", "low"): 272,
    ("1536x1024", "low"): 400,
    ("1024x1536", "low"): 408,
    ("1024x1024", "medium"): 1056,
    ("1536x1024", "medium"): 1568,
    ("1024x1536", "medium"): 1584,
}
# Metnin token sayısı yerine sabit bir sayı. Gerçekte kısa metin 34 token tuttu (#350).
PROMPT_TOKENS = 34
# slow, uygulamanın sağlayıcıya verdiği 180 saniyeden uzun sürer. Sonuç timeout olur.
SLOW_SECONDS = 200.0


class FakeKeyFaults:
    """Bildirilen anahtarları saklar (ports/key_faults.py)."""

    def __init__(self) -> None:
        self.reported: list[tuple[uuid.UUID, str, int]] = []

    async def report(self, key_id: uuid.UUID, gateway_model_name: str, status: int) -> None:
        self.reported.append((key_id, gateway_model_name, status))


class FakeImageProvider:
    """Her istekte aynı davranır. delay her davranıştan önce beklenir."""

    def __init__(
        self,
        behavior: FakeBehavior = "ok",
        *,
        delay: float = 0.0,
        slow_seconds: float = SLOW_SECONDS,
    ) -> None:
        self.behavior = behavior
        self._delay = delay
        self._slow_seconds = slow_seconds

    async def generate(self, request: ImageRequest) -> ImageResult:
        if self._delay:
            await asyncio.sleep(self._delay)
        match self.behavior:
            case "reject":
                raise ImageRejectedError("sahte red")
            case "error":
                raise ImageProviderError("sahte hata")
            case "hang":
                # Çökme denemesi içindir. Süreç öldürülene ya da görev iptal edilene kadar bekler.
                await asyncio.Event().wait()
            case "slow":
                await asyncio.sleep(self._slow_seconds)
        data = await asyncio.to_thread(png, request.width, request.height)
        if self.behavior == "no_usage":
            return ImageResult(data, None, None)
        output = IMAGE_TOKENS.get((request.size, request.quality), 272)
        return ImageResult(data, PROMPT_TOKENS, output)


@functools.lru_cache(maxsize=8)
def png(width: int, height: int) -> bytes:
    """Ek paket olmadan tek renkli bir PNG. 1024x1024 birkaç milisaniyede üretilir."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + crc

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes((91, 75, 255)) * width
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(row * height))
        + chunk(b"IEND", b"")
    )
