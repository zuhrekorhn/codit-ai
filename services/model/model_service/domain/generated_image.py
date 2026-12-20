"""Sağlayıcının ürettiği görsel ve token sayıları. Görsel saklanmaz, log'a yazılmaz."""

from dataclasses import dataclass
from typing import Literal

ImageContentType = Literal["image/png", "image/jpeg", "image/webp"]


@dataclass(frozen=True)
class ImageTokens:
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class GeneratedImage:
    content: bytes
    content_type: ImageContentType
    # Sağlayıcı token sayısı göndermediyse None. LiteLLM o zaman sayıları 0 yazar (#350).
    tokens: ImageTokens | None


def content_type_of(content: bytes) -> ImageContentType | None:
    """Türü baytların imzasından bulur. Sağlayıcının söylediği türe güvenilmez.

    Panel görseli bu türle gösterir. Görsel olmayan bayt tarayıcıya görsel diye verilmez.
    """
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    return None
