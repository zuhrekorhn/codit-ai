"""Görseli istenen boyuta getirme (ADR 0022). Gerçek hali adapters/pillow_resizer.py'de."""

from typing import Protocol

from media_jobs_service.domain.image_file import ContentType
from media_jobs_service.ports.unavailable import UnavailableError


class ImageNotResizableError(Exception):
    """Görsel çözülemedi ya da çözmek için çok büyük. Tekrar denemek işe yaramaz."""


class ResizerBusyError(UnavailableError):
    """Süren boyutlandırmalar dolu, istenen sürede yer açılmadı."""

    def __init__(self) -> None:
        super().__init__("resizer")


class ImageResizer(Protocol):
    async def resize(
        self, data: bytes, content_type: ContentType, size: tuple[int, int], *, wait: float
    ) -> bytes:
        """Görselin tam bu genişlik ve yükseklikteki hali, aynı türde.

        Oran farklıysa kenarları ortadan kırpılır, görsel esnetilmez. wait, yer beklenecek en
        uzun süredir (sn). Dolarsa ResizerBusyError.
        """
        ...
