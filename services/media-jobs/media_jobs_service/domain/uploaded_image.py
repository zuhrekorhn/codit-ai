"""Kullanıcının yüklediği görselin kontrolü (ADR 0021).

Görsel çözülmez, dosyanın bölümleri sırayla gezilir. Yalnızca görseli göstermek için gereken
bölümler kalır. Konum, cihaz, tarih, yorum ve dosyanın arkasına eklenen her şey silinir. Yarım
kalmış dosya kabul edilmez.
"""

import re
import zlib
from dataclasses import dataclass
from typing import Literal

from media_jobs_service.domain.image_file import ContentType, content_type_of, png_dimensions

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_SIDE = 4096

RejectReason = Literal["unsupported_file_type", "unreadable_image", "image_too_large"]

_PNG_SIGNATURE_SIZE = 8
_PNG_KEPT = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP"}
_PNG_KEPT |= {b"sBIT", b"cICP"}

_SOI, _EOI, _SOS, _ICC = 0xD8, 0xD9, 0xDA, 0xE2
# Görselin ölçüsünü taşıyan bölümler (SOF0-SOF15). Aradaki üç numara başka işler içindir.
_FRAMES = set(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}
# JFIF başlığı ve Adobe'nin renk bilgisi. Diğer uygulama bölümleri ve yorum (FE) silinir.
_JPEG_APPS_KEPT = {0xE0, 0xEE}
# Sıkıştırılmış verideki FF 00 kaçış, FF D0-D7 yeniden başlatmadır. Bir sonraki bölüm başka bir
# işaretle başlar.
_NEXT_MARKER = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")

_WEBP_KEPT = {b"VP8X", b"ICCP", b"ALPH", b"VP8 ", b"VP8L"}
_WEBP_ANIMATED = 0x02
_WEBP_EXIF_AND_XMP = 0x0C


class ImageRejectedError(Exception):
    def __init__(self, reason: RejectReason) -> None:
        super().__init__(reason)
        self.reason: RejectReason = reason


@dataclass(frozen=True, repr=False)
class CleanImage:
    content: bytes
    content_type: ContentType
    width: int
    height: int


def clean_image(data: bytes) -> CleanImage:
    """Görselin gizli bilgileri silinmiş hali. Kabul edilmezse ImageRejectedError."""
    content_type = content_type_of(data)
    if content_type is None:
        raise ImageRejectedError("unsupported_file_type")
    clean = {"image/png": _clean_png, "image/jpeg": _clean_jpeg, "image/webp": _clean_webp}
    try:
        content, (width, height) = clean[content_type](data)
    except (IndexError, ValueError):
        raise ImageRejectedError("unreadable_image") from None
    if width < 1 or height < 1:
        raise ImageRejectedError("unreadable_image")
    if max(width, height) > MAX_SIDE:
        raise ImageRejectedError("image_too_large")
    return CleanImage(content, content_type, width, height)


def _take(data: bytes, start: int, size: int) -> bytes:
    """Dosya erken bittiyse ValueError. Dilimleme tek başına eksik parça döndürürdü."""
    part = data[start : start + size]
    if len(part) != size:
        raise ValueError("Dosya yarım")
    return part


def _clean_png(data: bytes) -> tuple[bytes, tuple[int, int]]:
    dimensions = png_dimensions(data)
    if dimensions is None:
        raise ValueError("PNG'nin başlığı okunamadı")
    kept = [data[:_PNG_SIGNATURE_SIZE]]
    position, name = _PNG_SIGNATURE_SIZE, b""
    while name != b"IEND":
        size = int.from_bytes(_take(data, position, 4), "big")
        chunk = _take(data, position, size + 12)
        name = chunk[4:8]
        if zlib.crc32(chunk[4:-4]) != int.from_bytes(chunk[-4:], "big"):
            raise ValueError("PNG'nin bir bölümü bozuk")
        if name == b"acTL":
            raise ImageRejectedError("unsupported_file_type")
        if name in _PNG_KEPT:
            kept.append(chunk)
        position += len(chunk)
    if not any(chunk[4:8] == b"IDAT" for chunk in kept):
        raise ValueError("PNG'de görsel yok")
    return b"".join(kept), dimensions


def _clean_jpeg(data: bytes) -> tuple[bytes, tuple[int, int]]:
    kept = [data[:2]]
    position, dimensions, has_pixels = 2, None, False
    while True:
        marker = _marker(data, position)
        if marker == _EOI:
            break
        size = int.from_bytes(_take(data, position + 2, 2), "big")
        if size < 2:
            raise ValueError("JPEG bölümünün boyu yanlış")
        end = position + 2 + size
        part = _take(data, position, size + 2)
        if marker in _FRAMES:
            dimensions = int.from_bytes(part[7:9], "big"), int.from_bytes(part[5:7], "big")
        if marker == _SOS:
            # Bu bölümün arkasından görselin sıkıştırılmış verisi gelir, onun boyu yazmaz.
            found = _NEXT_MARKER.search(data, end)
            if found is None:
                raise ValueError("JPEG yarım")
            part, end, has_pixels = data[position : found.start()], found.start(), True
        if _is_kept(marker, part):
            kept.append(part)
        position = end
    if dimensions is None or not has_pixels:
        raise ValueError("JPEG'de görsel yok")
    return b"".join([*kept, bytes((0xFF, _EOI))]), dimensions


def _marker(data: bytes, position: int) -> int:
    marker = _take(data, position, 2)
    if marker[0] != 0xFF or marker[1] in (0x00, 0xFF, _SOI):
        raise ValueError("JPEG bölümü işaretle başlamıyor")
    return marker[1]


def _is_kept(marker: int, part: bytes) -> bool:
    if marker == _ICC:
        return part[4:].startswith(b"ICC_PROFILE\x00")
    return marker < 0xE0 or marker in _JPEG_APPS_KEPT


def _clean_webp(data: bytes) -> tuple[bytes, tuple[int, int]]:
    end = 8 + int.from_bytes(data[4:8], "little")
    _take(data, 0, end)
    kept, position, dimensions = [b"WEBP"], 12, None
    while position < end:
        name = _take(data, position, 4)
        size = int.from_bytes(_take(data, position + 4, 4), "little")
        body = _take(data, position + 8, size)
        if name == b"VP8X":
            if body[0] & _WEBP_ANIMATED:
                raise ImageRejectedError("unsupported_file_type")
            body = bytes((body[0] & ~_WEBP_EXIF_AND_XMP,)) + body[1:]
        elif name in (b"VP8 ", b"VP8L"):
            dimensions = _webp_dimensions(name, body)
        if name in _WEBP_KEPT:
            # Bölümler çift sayıda bayt kaplar, tek kalan bir sıfırla tamamlanır.
            kept.append(name + size.to_bytes(4, "little") + body + b"\x00" * (size % 2))
        position += 8 + size + size % 2
    if dimensions is None:
        raise ValueError("WebP'de görsel yok")
    content = b"".join(kept)
    return b"RIFF" + len(content).to_bytes(4, "little") + content, dimensions


def _webp_dimensions(name: bytes, body: bytes) -> tuple[int, int]:
    if name == b"VP8L":
        bits = int.from_bytes(_take(body, 1, 4), "little")
        return (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1
    if _take(body, 3, 3) != b"\x9d\x01\x2a":
        raise ValueError("WebP görseli okunamadı")
    size = _take(body, 6, 4)
    return (
        int.from_bytes(size[:2], "little") & 0x3FFF,
        int.from_bytes(size[2:], "little") & 0x3FFF,
    )
