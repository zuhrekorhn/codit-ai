"""Görsel isteğinin ayarları (contracts/openapi/common.yaml, ImageOptions)."""

from dataclasses import dataclass
from typing import Literal

ImageAspect = Literal["square", "landscape", "portrait", "wide", "tall"]
ImageQuality = Literal["low", "medium"]


@dataclass(frozen=True)
class ImageSize:
    """Piksel."""

    width: int
    height: int


@dataclass(frozen=True)
class ImageOptions:
    aspect: ImageAspect
    quality: ImageQuality
    # Kullanıcının mesajına yazdığı boyut (ADR 0022). Görsel bu boyutta üretilmez, istenen boyuttaki
    # dosya indirilirken hazırlanır. media-jobs'a ve olaylara gitmez.
    size: ImageSize | None = None
