"""Sağlayıcının verdiği dosyanın türü ilk baytlarından bulunur."""

import struct
import zlib

import pytest

from media_jobs_service.domain.image_file import content_type_of, png_dimensions

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _png(width: int, height: int) -> bytes:
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    chunk = b"IHDR" + header
    return PNG_SIGNATURE + struct.pack(">I", 13) + chunk + struct.pack(">I", zlib.crc32(chunk))


@pytest.mark.parametrize(
    ("data", "content_type"),
    [
        (_png(1024, 1024), "image/png"),
        (b"\xff\xd8\xff\xe0" + b"\x00" * 20, "image/jpeg"),
        (b"RIFF\x24\x00\x00\x00WEBPVP8 ", "image/webp"),
        (b'<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>', None),
        (b"<!DOCTYPE html><html></html>", None),
        (b"GIF89a" + b"\x00" * 10, None),
        (b"RIFF\x24\x00\x00\x00WAVE", None),
        (b"", None),
    ],
    ids=["png", "jpeg", "webp", "svg", "html", "gif", "riff ama webp değil", "boş"],
)
def test_tur_ilk_baytlardan_bulunur(data: bytes, content_type: str | None) -> None:
    assert content_type_of(data) == content_type


def test_png_boyutu_ihdrden_okunur() -> None:
    assert png_dimensions(_png(1536, 1024)) == (1536, 1024)


@pytest.mark.parametrize(
    "data",
    [
        _png(0, 1024),
        _png(1024, 1024)[:20],
        PNG_SIGNATURE + b"\x00\x00\x00\x0dIDAT" + b"\x00" * 13,
        b"\xff\xd8\xff\xe0" + b"\x00" * 30,
    ],
    ids=["sıfır genişlik", "kısa", "ilk parça IHDR değil", "png değil"],
)
def test_okunamayan_png_boyutu_yok(data: bytes) -> None:
    assert png_dimensions(data) is None
