"""Görselin ayarlarının tbl_messages'taki sütunları (SCHEMA.md)."""

from typing import Any

from sqlalchemy import Row

from chat_service.domain.image import ImageOptions, ImageSize


def image_columns(image: ImageOptions | None) -> dict[str, str | int]:
    """Ayar hem kullanıcı mesajına hem cevaba yazılır."""
    if image is None:
        return {}
    columns: dict[str, str | int] = {
        "image_aspect": image.aspect,
        "image_quality": image.quality,
    }
    if image.size is not None:
        columns |= {"image_width": image.size.width, "image_height": image.size.height}
    return columns


def image_options(row: Row[Any]) -> ImageOptions | None:
    """Metin sırasında None."""
    if row.image_aspect is None:
        return None
    size = None if row.image_width is None else ImageSize(row.image_width, row.image_height)
    return ImageOptions(row.image_aspect, row.image_quality, size)
