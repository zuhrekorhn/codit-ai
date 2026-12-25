"""PillowResizer: görselin istenen boyuttaki hali. Gerçek Pillow ile."""

import asyncio
import io
import threading

import pytest
from image_samples import png
from PIL import Image

from media_jobs_service.adapters import pillow_resizer
from media_jobs_service.adapters.pillow_resizer import AI_GENERATED, PillowResizer, resized
from media_jobs_service.domain.image_file import ContentType
from media_jobs_service.ports.image_resizer import ImageNotResizableError, ResizerBusyError

pytestmark = pytest.mark.anyio

RED, GREEN, BLUE = (255, 0, 0), (0, 255, 0), (0, 0, 255)


def _picture(width: int = 90, height: int = 60, name: str = "PNG", mode: str = "RGB") -> bytes:
    """Üst üçte biri kırmızı, ortası yeşil, altı mavi."""
    picture = Image.new(mode, (width, height), GREEN)
    picture.paste(RED, (0, 0, width, height // 3))
    picture.paste(BLUE, (0, height - height // 3, width, height))
    output = io.BytesIO()
    picture.save(output, name)
    return output.getvalue()


def _open(data: bytes) -> Image.Image:
    picture = Image.open(io.BytesIO(data))
    picture.load()
    return picture


@pytest.mark.parametrize("size", [(30, 20), (16, 16), (400, 100), (100, 400), (180, 120)])
@pytest.mark.parametrize(
    ("content_type", "name"),
    [("image/png", "PNG"), ("image/jpeg", "JPEG"), ("image/webp", "WEBP")],
)
def test_tam_istenen_boyutta_ayni_turde_doner(
    content_type: ContentType, name: str, size: tuple[int, int]
) -> None:
    picture = _open(resized(_picture(name=name), content_type, size))

    assert (picture.size, picture.format) == (size, name)


def test_oran_uymayinca_ortasi_kalir_gorsel_esnemez() -> None:
    # 90x60'tan 90x20: üstteki ve alttaki renkler kesilir. Esneseydi üç renk de kalırdı.
    picture = _open(resized(_picture(), "image/png", (90, 20)))

    assert [picture.getpixel((45, y)) for y in (3, 10, 16)] == [GREEN] * 3


def test_saydamlik_korunur() -> None:
    output = io.BytesIO()
    Image.new("RGBA", (40, 40), (0, 0, 0, 0)).save(output, "PNG")

    assert _open(resized(output.getvalue(), "image/png", (20, 20))).getpixel((5, 5)) == (0, 0, 0, 0)


@pytest.mark.parametrize(
    ("content_type", "name"),
    [("image/png", "PNG"), ("image/jpeg", "JPEG"), ("image/webp", "WEBP")],
)
def test_yapay_zeka_etiketi_yazilir(content_type: ContentType, name: str) -> None:
    assert AI_GENERATED.encode() in resized(_picture(name=name), content_type, (20, 20))


@pytest.mark.parametrize(
    "data",
    [b"", b"\x89PNG\r\n\x1a\n" + b"x" * 50, _picture()[:-60], _picture(name="JPEG")],
    ids=["bos", "bozuk", "yarim", "baska-tur"],
)
def test_acilamayan_gorsel(data: bytes) -> None:
    with pytest.raises(ImageNotResizableError) as caught:
        resized(data, "image/png", (20, 20))

    assert caught.value.__cause__ is None


def test_cok_buyuk_gorselin_pikselleri_acilmaz(monkeypatch: pytest.MonkeyPatch) -> None:
    def opened(*_: object) -> None:
        raise AssertionError("pikseller açılmamalı")

    monkeypatch.setattr(Image.Image, "convert", opened)

    with pytest.raises(ImageNotResizableError):
        resized(png(5000, 5000), "image/png", (20, 20))


async def test_yer_yoksa_beklemez_is_bitince_yer_acilir(monkeypatch: pytest.MonkeyPatch) -> None:
    go = threading.Event()

    def slow(*_: object) -> bytes:
        go.wait(10)
        return b"bitti"

    monkeypatch.setattr(pillow_resizer, "resized", slow)
    resizer = PillowResizer(workers=1)
    try:
        first = asyncio.create_task(resizer.resize(b"", "image/png", (20, 20), wait=1))
        await asyncio.sleep(0.05)
        # Çağıran vazgeçer, ama thread sürdüğü için yer hâlâ doludur.
        first.cancel()
        with pytest.raises(ResizerBusyError):
            await resizer.resize(b"", "image/png", (20, 20), wait=0.05)
        go.set()
        assert await resizer.resize(b"", "image/png", (20, 20), wait=5) == b"bitti"
    finally:
        go.set()
        resizer.close()
