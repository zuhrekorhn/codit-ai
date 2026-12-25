"""Görseli Pillow ile boyutlandırır (ports/image_resizer.py'nin gerçek hali).

Pillow görselin piksellerini açan kütüphanedir. Açılan görsel dosyadan çok daha büyüktür, bu yüzden
ölçü piksellerden önce başlıktan okunur ve aynı anda en fazla WORKERS görsel açılır. İş ayrı bir
havuzda yapılır, depo çağrılarının yerini almaz.

Yeniden kaydedilen dosyada OpenAI'ın içerik kaydı (C2PA) kalmaz. Dosyanın yapay zekâyla üretildiği
belli olsun diye IPTC'nin bunun için tanımladığı etiket yazılır.
"""

import asyncio
import io
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from PIL import Image, ImageOps, PngImagePlugin

from media_jobs_service.domain.image_file import ContentType
from media_jobs_service.ports.image_resizer import ImageNotResizableError, ResizerBusyError

WORKERS = 2
# OpenAI en çok 8,3 milyon piksel üretiyor. Fazlası açılmaz.
MAX_SOURCE_PIXELS = 4096 * 4096
JPEG_QUALITY = 90
# 4000x4000 gerçek bir görselde 6 (varsayılan) 3,9 sn, 3 ise 1,6 sn sürdü. Dosya %6 büyüyor.
PNG_COMPRESSION = 3

_FORMATS: dict[ContentType, str] = {
    "image/png": "PNG",
    "image/jpeg": "JPEG",
    "image/webp": "WEBP",
}
AI_GENERATED = "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"
_XMP = (
    '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
    '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
    '<rdf:Description rdf:about="" '
    'xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/" '
    f'Iptc4xmpExt:DigitalSourceType="{AI_GENERATED}"/>'
    "</rdf:RDF></x:xmpmeta>"
)


class PillowResizer:
    """Olay döngüsüne bağlıdır, main.py'de kurulur ve kapanışta kapatılır."""

    def __init__(self, *, workers: int = WORKERS) -> None:
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="resize")
        self._free = asyncio.Semaphore(workers)

    async def resize(
        self, data: bytes, content_type: ContentType, size: tuple[int, int], *, wait: float
    ) -> bytes:
        try:
            async with asyncio.timeout(wait):
                await self._free.acquire()
        except TimeoutError:
            raise ResizerBusyError from None
        loop = asyncio.get_running_loop()
        try:
            future = loop.run_in_executor(self._executor, resized, data, content_type, size)
        except BaseException:
            self._free.release()
            raise
        # Çağıran vazgeçse de thread çalışmaya devam eder, yer ancak o bitince açılır.
        future.add_done_callback(self._finished)
        return await asyncio.shield(future)

    def close(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _finished(self, future: asyncio.Future[bytes]) -> None:
        self._free.release()
        if not future.cancelled():
            # Çağıran vazgeçtiyse hatayı kimse almaz, asyncio onu ERROR olarak yazardı.
            future.exception()


def resized(data: bytes, content_type: ContentType, size: tuple[int, int]) -> bytes:
    try:
        return _resized(data, _FORMATS[content_type], size)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        # Pillow'un hatası dosyanın parçasını taşıyabilir, zincire girmez.
        raise ImageNotResizableError from None


def _resized(data: bytes, name: str, size: tuple[int, int]) -> bytes:
    with Image.open(io.BytesIO(data), formats=[name]) as source:
        if source.width * source.height > MAX_SOURCE_PIXELS:
            raise ValueError("Görsel çok büyük")
        profile = source.info.get("icc_profile")
        has_alpha = name != "JPEG" and source.has_transparency_data
        picture = ImageOps.fit(
            source.convert("RGBA" if has_alpha else "RGB"), size, Image.Resampling.LANCZOS
        )
    output = io.BytesIO()
    picture.save(output, name, icc_profile=profile, **_options(name))
    return output.getvalue()


def _options(name: str) -> dict[str, Any]:
    if name == "PNG":
        info = PngImagePlugin.PngInfo()
        info.add_itxt("XML:com.adobe.xmp", _XMP)
        return {"pnginfo": info, "compress_level": PNG_COMPRESSION}
    return {"quality": JPEG_QUALITY, "xmp": _XMP.encode()}
