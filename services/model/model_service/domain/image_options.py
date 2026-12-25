"""Görsel modelinin boyut tablosu: her oran ve kalite için boyut ve görselin token sayısı.

OpenAI görseli token başına ücretlendiriyor ve görselin token'ı boyutla kaliteye bağlı (#350).
Tutarı bu tablodan hesaplıyorum, çünkü büyük görsel daha pahalı olmak zorunda değil.
Değerler common.yaml'daki ImageAspect ve ImageQuality ile aynıdır.
"""

from dataclasses import dataclass
from typing import Literal, get_args

ImageAspect = Literal["square", "landscape", "portrait", "wide", "tall"]
ImageQuality = Literal["low", "medium"]

ASPECTS: tuple[ImageAspect, ...] = get_args(ImageAspect)
# Bu oranlar her modelde olmalıdır. wide ve tall isteğe bağlıdır, her model onları üretemeyebilir.
REQUIRED_ASPECTS: tuple[ImageAspect, ...] = ("square", "landscape", "portrait")
QUALITIES: tuple[ImageQuality, ...] = get_args(ImageQuality)
# Tablonun bir satırının anahtarı: oran ve kalite.
OptionKey = tuple[ImageAspect, ImageQuality]


@dataclass(frozen=True)
class ImageOption:
    """Bir oran ve kalitenin satırı.

    expected_output_tokens: görselin token sayısı. Birim fiyatlı (fal) modelde None.
    measured: değer gerçek modelle ölçüldü. Ölçülmemiş değer tahmindir.
    """

    aspect: ImageAspect
    quality: ImageQuality
    width: int
    height: int
    expected_output_tokens: int | None
    measured: bool

    @property
    def size(self) -> str:
        """Sağlayıcıya gönderilen boyut, ör. 1024x1024."""
        return f"{self.width}x{self.height}"
