"""Görseli üreten sağlayıcı. Gerçeği adapters/litellm_images.py, testlerinki tests/support'ta.

Süreyi uygulama koyar, adapter kendi zaman aşımını koymaz. İstek metni hiçbir hatanın mesajında,
log'da ya da repr'de görünmez. Hatalar zincirsiz fırlatılır (__cause__ ve __context__ boş), çünkü
alttaki HTTP hatası isteğin gövdesini, yani metni taşır.

Hangi hatanın hangi sonuca gittiği contracts/events/README.md'deki "Hata kodları" tablosundadır.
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
    """Sağlayıcı görsel vermedi: istek hiç gitmedi ya da bir hata kodu döndü. Sonuç
    provider_error.

    Mesaj yalnızca sabit bir sebeptir, sağlayıcının metni taşınmaz.
    """


class ImageKeyRefusedError(ImageProviderError):
    """Sağlayıcı anahtarı kabul etmedi ya da anahtar bu modeli açmıyor (401, 402, 403, 404). Sonuç
    yine provider_error, istek başka bir anahtarla tekrar edilmez."""

    def __init__(self, status: int) -> None:
        super().__init__(f"status {status}")
        self.status = status


class ImageTimedOutError(Exception):
    """Ara katman ya da sağlayıcı bekleme süresinin dolduğunu söyledi (408, 504). Sağlayıcı
    ücret almış olabilir. Sonuç timeout."""


class ImageInterruptedError(Exception):
    """İstek gitti ama cevap gelmeden bağlantı koptu. Sağlayıcı ücret almış olabilir. Sonuç
    interrupted."""


class ImageUnreadableError(Exception):
    """Sağlayıcı görseli verdi (200) ama cevap okunamadı. Ücret alınmıştır. Sonuç save_failed.

    Cevaptan okunabilen token sayıları taşınır, gövdenin kendisi taşınmaz.
    """

    def __init__(self, input_tokens: int | None = None, output_tokens: int | None = None) -> None:
        super().__init__()
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


class ImageProvider(Protocol):
    async def generate(self, request: ImageRequest) -> ImageResult:
        """Yukarıdaki hatalardan birini verebilir. Başka bir hata beklenmeyen hata sayılır."""
        ...
