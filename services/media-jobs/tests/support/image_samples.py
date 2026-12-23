"""Testlerin yüklediği küçük görseller. Görsel kütüphanesi gerekmesin diye elle kurulur."""

import struct
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SECRET = b"41.0082N 28.9784E"


def png_chunk(name: bytes, data: bytes = b"") -> bytes:
    body = name + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))


def png(width: int = 4, height: int = 2, *extra: bytes) -> bytes:
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = zlib.compress((b"\x00" + b"\xdc\x14\x14" * 4) * 2)
    return b"".join(
        (
            PNG_SIGNATURE,
            png_chunk(b"IHDR", header),
            *extra,
            png_chunk(b"IDAT", pixels),
            png_chunk(b"IEND"),
        )
    )


def segment(marker: int, data: bytes) -> bytes:
    return bytes((0xFF, marker)) + struct.pack(">H", len(data) + 2) + data


def frame(width: int, height: int) -> bytes:
    return segment(0xC0, struct.pack(">BHH", 8, height, width) + b"\x01\x01\x11\x00")


# İçinde kaçış (FF 00) ve yeniden başlatma işareti (FF D0) olan sıkıştırılmış veri.
SCAN = segment(0xDA, b"\x01\x01\x00\x00\x3f\x00") + b"\x12\xff\x00\x34\xff\xd0\x56"


def jpeg(width: int = 4, height: int = 2, *extra: bytes) -> bytes:
    start = b"\xff\xd8" + segment(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
    return start + b"".join(extra) + frame(width, height) + SCAN + b"\xff\xd9"


def riff_chunk(name: bytes, data: bytes) -> bytes:
    return name + struct.pack("<I", len(data)) + data + b"\x00" * (len(data) % 2)


def webp(*chunks: bytes) -> bytes:
    body = b"WEBP" + b"".join(chunks)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def vp8(width: int = 4, height: int = 2) -> bytes:
    size = struct.pack("<HH", width, height)
    return riff_chunk(b"VP8 ", b"\x10\x00\x00\x9d\x01\x2a" + size + b"\x00" * 5)


def vp8l(width: int = 4, height: int = 2) -> bytes:
    bits = (width - 1) | (height - 1) << 14
    return riff_chunk(b"VP8L", b"\x2f" + struct.pack("<I", bits) + b"\x00" * 4)


def vp8x(flags: int, width: int = 4, height: int = 2) -> bytes:
    size = (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    return riff_chunk(b"VP8X", bytes((flags, 0, 0, 0)) + size)
