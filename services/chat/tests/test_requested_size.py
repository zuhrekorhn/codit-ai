"""Kullanıcının yazdığı görsel boyutunu okuma kuralı (domain/requested_size.py)."""

import pytest

from chat_service.domain.image import ImageOptions, ImageSize
from chat_service.domain.requested_size import (
    UnsupportedImageSizeError,
    crop_note,
    read_resize,
    read_size,
    with_common_aspect,
    with_typed_size,
)

SQUARE = ImageOptions("square", "low")


@pytest.mark.parametrize(
    ("text", "size"),
    [
        ("100x100 piksel kırmızı elma çiz", (100, 100)),
        ("512 x 512 piksel olsun", (512, 512)),
        ("800'e 200 bir afiş", (800, 200)),
        ("800\u2019e 200 bir afiş", (800, 200)),
        ("1920'ye 1080 duvar kağıdı", (1920, 1080)),
        ("800e 200 olsun", (800, 200)),
        ("1.920x1.080 manzara", (1920, 1080)),
        ("1920\u00d71080 manzara", (1920, 1080)),
        ("300*250 reklam", (300, 250)),
        ("800X200 boyutlarında elma", (800, 200)),
        ("16x16 piksel ikon", (16, 16)),
        ("64x64px ikon", (64, 64)),
        ("50X50 PİKSEL İKON", (50, 50)),
        ("800px x 200px afiş", (800, 200)),
        ("500x500'e getir", (500, 500)),
        ("500x500lük bir kedi", (500, 500)),
        ("Boyut:800x200.", (800, 200)),
        ("kedi çiz (640x480)", (640, 480)),
        ("100x100 değil 200x200 olsun", (200, 200)),
        ("100x100 piksel olmasın, 300x300 yap", (300, 300)),
        ("10x15 cm çerçevede 400x600 piksel", (400, 600)),
        ("800x200 mor elma", (800, 200)),
        ("800x200 ince çizgi", (800, 200)),
        ("800x200 gramofon", (800, 200)),
        ("8000x8000 kedi", (8000, 8000)),
        ("10x5000 piksel çizgi", (10, 5000)),
    ],
)
def test_boyut_okunur(text: str, size: tuple[int, int]) -> None:
    assert read_size(text) == ImageSize(*size)


@pytest.mark.parametrize(
    "text",
    [
        "Kırmızı bir elma çiz",
        "3x4 bir tablo çiz",
        "2x hızlı giden araba",
        "4x4 arazi aracı",
        "50x70 poster",
        "10x15 cm fotoğraf",
        "100x150cm tablo",
        "100x150 cm'lik tablo",
        "100 x 150 metre bir havuz",
        "100x100x100 küp",
        "1500'e 200 lira yazan etiket",
        "300'e 200 kişi bir savaş",
        "img_100x100.png gibi",
        "logo100x100",
        "A-100x200 kodlu parça",
        "100x100 olmasın",
        "100x100 değil",
        "2024'e 5 kala",
        "123456x100",
        "1.5x100",
        "100x1.5",
    ],
)
def test_boyut_olmayan_sayilar_okunmaz(text: str) -> None:
    assert read_size(text) is None


@pytest.mark.parametrize(
    ("text", "aspect"),
    [
        ("100x100", "square"),
        ("500x450", "square"),
        ("1920x1080", "landscape"),
        ("800x400", "landscape"),
        ("800x200", "wide"),
        ("1080x1920", "portrait"),
        ("200x800", "tall"),
    ],
)
def test_yazilan_boyut_oranin_yerine_gecer(text: str, aspect: str) -> None:
    options = with_typed_size(ImageOptions("portrait", "low"), text)

    assert (options.aspect, options.quality, options.size) == (aspect, "low", read_size(text))


def test_boyut_yazilmadiysa_ayar_oldugu_gibi_kalir() -> None:
    sized = ImageOptions("square", "low", ImageSize(100, 100))

    assert with_typed_size(SQUARE, "Kedi çiz") == SQUARE
    assert with_typed_size(sized, "Tüyleri beyaz olsun") == sized


@pytest.mark.parametrize(
    "text",
    [
        "8000x8000",
        "4097x4097",
        "15x15 piksel",
        "10x5000 piksel",
        "4096x100",
        "100x4096",
        "3000x200",
    ],
)
def test_yapilamayan_boyut_cizilmeden_reddedilir(text: str) -> None:
    with pytest.raises(UnsupportedImageSizeError):
        with_typed_size(SQUARE, text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("800x200", ["yatay", "%52", "üstünde ve altında"]),
        ("200x800", ["dikey", "%52", "solunda ve sağında"]),
    ],
)
def test_cok_kirpilacak_gorselde_konu_ortada_istenir(text: str, expected: list[str]) -> None:
    note = crop_note(with_typed_size(SQUARE, text))

    assert all(part in note for part in expected)


@pytest.mark.parametrize("text", ["Kedi çiz", "100x100", "4000x4000", "1536x1024"])
def test_kirpilmayacak_gorselde_not_yoktur(text: str) -> None:
    assert crop_note(with_typed_size(SQUARE, text)) == ""


@pytest.mark.parametrize(
    "text",
    [
        "bunu 500x500 yap",
        "Bunu 500x500 piksel yap",
        "500x500 olsun",
        "500x500",
        "Görselin boyutunu 500x500 piksele getirir misin?",
        "BOYUTU 500X500 YAP",
        "lütfen aynı görseli 500'e 500 olarak ver",
        "500x500lük yap",
        "Bunu 500x500'e küçültür müsün",
    ],
)
def test_yalnizca_boyut_isteyen_mesaj_taninir(text: str) -> None:
    assert read_resize(text) == ImageSize(500, 500)


@pytest.mark.parametrize(
    "text",
    [
        "500x500 kedi çiz",
        "500x500 bir görsel oluştur",
        "bunu 500x500 yap ve arka planı mavi olsun",
        "yeniden çiz, 500x500 olsun",
        "500x500 yaprak",
        "bunu yap",
        "bunu küçült",
    ],
)
def test_baska_bir_sey_de_isteyen_mesaj_yeniden_cizilir(text: str) -> None:
    assert read_resize(text) is None


def test_modelde_genis_oran_yoksa_yatay_denenir() -> None:
    wide = with_typed_size(SQUARE, "800x200")

    assert with_common_aspect(wide) == ImageOptions("landscape", "low", ImageSize(800, 200))
    assert with_common_aspect(with_typed_size(SQUARE, "100x100")) is None
    assert with_common_aspect(ImageOptions("wide", "low")) is None


def test_yatayda_da_cok_kirpilacak_boyut_reddedilir() -> None:
    with pytest.raises(UnsupportedImageSizeError):
        with_common_aspect(with_typed_size(SQUARE, "2000x250"))
