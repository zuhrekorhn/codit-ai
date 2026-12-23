"""Yüklenen görselin kontrolü ve gizli bilgilerinin silinmesi (ADR 0021)."""

import pytest
from image_samples import (
    PNG_SIGNATURE,
    SECRET,
    frame,
    jpeg,
    png,
    png_chunk,
    riff_chunk,
    segment,
    vp8,
    vp8l,
    vp8x,
    webp,
)

from media_jobs_service.domain.uploaded_image import ImageRejectedError, clean_image


@pytest.mark.parametrize(
    ("data", "content_type"),
    [
        (png(640, 480), "image/png"),
        (jpeg(640, 480), "image/jpeg"),
        (webp(vp8(640, 480)), "image/webp"),
        (webp(vp8l(640, 480)), "image/webp"),
        (webp(vp8x(0, 640, 480), vp8(640, 480)), "image/webp"),
    ],
    ids=["png", "jpeg", "webp", "kayıpsız webp", "genişletilmiş webp"],
)
def test_gorselin_turu_ve_olcusu_dosyadan_okunur(data: bytes, content_type: str) -> None:
    image = clean_image(data)

    assert (image.content_type, image.width, image.height) == (content_type, 640, 480)
    # Silinecek bir şey yoksa dosya aynen kalır.
    assert image.content == data


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (jpeg(4, 2, segment(0xE1, b"Exif\x00\x00" + SECRET)), jpeg()),
        (jpeg(4, 2, segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00" + SECRET)), jpeg()),
        (jpeg(4, 2, segment(0xED, b"Photoshop 3.0\x00" + SECRET)), jpeg()),
        (jpeg(4, 2, segment(0xFE, SECRET)), jpeg()),
        # Hareketli fotoğraf, görselin arkasına eklenmiş kısa bir video taşır.
        (jpeg() + SECRET, jpeg()),
        (png(4, 2, png_chunk(b"eXIf", SECRET)), png()),
        (png(4, 2, png_chunk(b"iTXt", SECRET)), png()),
        (png() + SECRET, png()),
        (webp(vp8x(0x0C), vp8(), riff_chunk(b"EXIF", SECRET)), webp(vp8x(0), vp8())),
        (webp(vp8x(0x04), vp8(), riff_chunk(b"XMP ", SECRET)), webp(vp8x(0), vp8())),
        (webp(vp8()) + SECRET, webp(vp8())),
    ],
    ids=[
        "jpeg exif",
        "jpeg xmp",
        "jpeg iptc",
        "jpeg yorum",
        "jpeg arkası",
        "png exif",
        "png metin",
        "png arkası",
        "webp exif",
        "webp xmp",
        "webp arkası",
    ],
)
def test_konum_ve_yorum_dosyadan_silinir(data: bytes, expected: bytes) -> None:
    assert SECRET in data

    assert clean_image(data).content == expected


def test_renk_profili_kalir() -> None:
    profile = segment(0xE2, b"ICC_PROFILE\x00\x01\x01renk")

    assert clean_image(jpeg(4, 2, profile)).content == jpeg(4, 2, profile)


def test_exif_icindeki_kucuk_resmin_olcusu_okunmaz() -> None:
    thumbnail = segment(0xE1, b"Exif\x00\x00" + jpeg(160, 120))

    image = clean_image(jpeg(2000, 1500, thumbnail))

    assert (image.width, image.height) == (2000, 1500)


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"", "unsupported_file_type"),
        (b"%PDF-1.7", "unsupported_file_type"),
        (b"<svg><script/></svg>", "unsupported_file_type"),
        (png(4, 2, png_chunk(b"acTL", b"\x00" * 8)), "unsupported_file_type"),
        (webp(vp8x(0x02), riff_chunk(b"ANIM", b"\x00" * 6)), "unsupported_file_type"),
        (png(4097, 1), "image_too_large"),
        (jpeg(1, 4097), "image_too_large"),
        (png()[:-4], "unreadable_image"),
        (png().replace(b"IDAT", b"IDAX"), "unreadable_image"),
        (PNG_SIGNATURE + png()[8:33] + png_chunk(b"IEND"), "unreadable_image"),
        (jpeg()[:-2], "unreadable_image"),
        (jpeg()[:30], "unreadable_image"),
        (b"\xff\xd8" + frame(4, 2) + b"\xff\xd9", "unreadable_image"),
        (b"\xff\xd8\xff\xe0\x00\x00", "unreadable_image"),
        (jpeg(4, 0), "unreadable_image"),
        (webp(vp8())[:-6], "unreadable_image"),
        (webp(vp8x(0)), "unreadable_image"),
        (webp(riff_chunk(b"VP8 ", b"\x10")), "unreadable_image"),
    ],
    ids=[
        "boş",
        "pdf",
        "svg",
        "hareketli png",
        "hareketli webp",
        "geniş",
        "uzun",
        "yarım png",
        "bozuk png",
        "görselsiz png",
        "yarım jpeg",
        "başı kalan jpeg",
        "görselsiz jpeg",
        "boyu yanlış bölüm",
        "sıfır yükseklik",
        "yarım webp",
        "görselsiz webp",
        "kısa webp",
    ],
)
def test_kabul_edilmeyen_dosya_nedeniyle_reddedilir(data: bytes, reason: str) -> None:
    with pytest.raises(ImageRejectedError) as error:
        clean_image(data)

    assert error.value.reason == reason
