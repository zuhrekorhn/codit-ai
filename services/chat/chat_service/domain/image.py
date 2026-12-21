"""Görsel isteğinin ayarları (contracts/openapi/common.yaml, ImageOptions)."""

from dataclasses import dataclass
from typing import Literal

ImageAspect = Literal["square", "landscape", "portrait"]
ImageQuality = Literal["low", "medium"]


@dataclass(frozen=True)
class ImageOptions:
    aspect: ImageAspect
    quality: ImageQuality
