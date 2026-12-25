"""Sağlayıcının verdiği dosyanın türü ve boyutu.

Tür dosyanın ilk baytlarından bulunur, sağlayıcının söylediğine güvenilmez. Yalnızca üç tür kabul
edilir. SVG ve HTML içinde betik taşıyabildiği için hiçbir zaman kabul edilmez.
"""

import uuid
from typing import Literal

ContentType = Literal["image/png", "image/jpeg", "image/webp"]

# Dosya en fazla 20 MiB'tır (ADR 0016).
MAX_FILE_BYTES = 20 * 1024 * 1024
# İndirirken istenebilecek boyutun kenarları (ADR 0022).
MIN_RESIZED_SIDE = 16
MAX_RESIZED_SIDE = 4096

EXTENSIONS: dict[ContentType, str] = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
}

_PNG = b"\x89PNG\r\n\x1a\n"
_JPEG = b"\xff\xd8\xff"


def content_type_of(data: bytes) -> ContentType | None:
    """Dosyanın türü. Tanınmıyorsa None."""
    if data.startswith(_PNG):
        return "image/png"
    if data.startswith(_JPEG):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def png_dimensions(data: bytes) -> tuple[int, int] | None:
    """PNG'nin genişliği ve yüksekliği, ilk parçadan (IHDR). Okunamazsa None."""
    if not data.startswith(_PNG) or data[12:16] != b"IHDR" or len(data) < 24:
        return None
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    if width == 0 or height == 0:
        return None
    return width, height


def object_key(workspace_id: uuid.UUID, file_id: uuid.UUID) -> str:
    """Dosyanın depodaki adı (SCHEMA.md, tbl_media_files.object_key). Kişisel veri taşımaz."""
    return f"{workspace_id}/{file_id}"
