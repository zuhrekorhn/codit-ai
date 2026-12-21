"""Görseli üreten sağlayıcı. Sahte hali adapters/fake_images.py'de, gerçeği #354'te gelir.

Süreyi uygulama koyar, adapter kendi zaman aşımını koymaz. İstek metni hiçbir hatanın mesajında,
log'da ya da repr'de görünmez.
"""

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class ImageRequest:
    gateway_model_name: str
    prompt: str = field(repr=False)
    size: str
    quality: str
    width: int
    height: int


@dataclass(frozen=True)
class ImageResult:
    """Sağlayıcının verdiği dosya. Tür ve boyut dosyanın kendisinden okunur, sağlayıcının
    söylediğine güvenilmez (domain/image_file.py). Bildirilmeyen token sayısı None."""

    data: bytes = field(repr=False)
    input_tokens: int | None
    output_tokens: int | None


class ImageRejectedError(Exception):
    """Sağlayıcı isteği içerik kuralları yüzünden reddetti. Sonuç rejected."""


class ImageProviderError(Exception):
    """Sağlayıcı görsel vermedi: hata döndü ya da cevabı anlaşılmadı. Sonuç provider_error.

    Mesaj yalnızca sabit bir sebeptir, sağlayıcının metni taşınmaz.
    """


class ImageProvider(Protocol):
    async def generate(self, request: ImageRequest) -> ImageResult:
        """ImageRejectedError ya da ImageProviderError verebilir."""
        ...
