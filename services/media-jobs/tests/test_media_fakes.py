"""Testlerin sahte görsel sağlayıcısı (tests/support/media_fakes.py)."""

import asyncio
import zlib

import pytest
from media_fakes import PROMPT_TOKENS, FakeImageProvider

from media_jobs_service.domain.image_file import content_type_of, png_dimensions
from media_jobs_service.ports.image_provider import (
    ImageProviderError,
    ImageRejectedError,
    ImageRequest,
    ImageResult,
)

pytestmark = pytest.mark.anyio

SECRET = "gizli-istek-metni"


def _request(size: str = "1024x1024", quality: str = "medium") -> ImageRequest:
    width, height = (int(side) for side in size.split("x"))
    return ImageRequest("gpt-image", SECRET, size, quality, width, height)


@pytest.mark.parametrize(
    ("size", "quality", "tokens"),
    [("1024x1024", "medium", 1056), ("1536x1024", "low", 400), ("1024x1536", "medium", 1584)],
)
async def test_gorsel_istenen_boyutta_gercek_bir_png_dir(
    size: str, quality: str, tokens: int
) -> None:
    request = _request(size, quality)

    result = await FakeImageProvider().generate(request)

    assert content_type_of(result.data) == "image/png"
    assert png_dimensions(result.data) == (request.width, request.height)
    assert (result.input_tokens, result.output_tokens) == (PROMPT_TOKENS, tokens)
    # Sıkıştırılmış veri gerçekten açılıyor: satır sayısı kadar satır var.
    start = result.data.index(b"IDAT") + 4
    length = int.from_bytes(result.data[start - 8 : start - 4], "big")
    rows = zlib.decompress(result.data[start : start + length])
    assert len(rows) == request.height * (1 + 3 * request.width)


async def test_tabloda_olmayan_boyutun_token_i_en_dusuktur() -> None:
    result = await FakeImageProvider().generate(_request("512x512", "high"))

    assert result.output_tokens == 272


async def test_kullanim_bildirmeyen_davranis_token_vermez() -> None:
    result = await FakeImageProvider("no_usage").generate(_request())

    assert (result.input_tokens, result.output_tokens) == (None, None)
    assert content_type_of(result.data) == "image/png"


@pytest.mark.parametrize(
    ("behavior", "error"), [("reject", ImageRejectedError), ("error", ImageProviderError)]
)
async def test_red_ve_hata_kendi_turuyle_gelir_ve_metni_tasimaz(
    behavior: str, error: type[Exception]
) -> None:
    with pytest.raises(error) as raised:
        await FakeImageProvider(behavior).generate(_request())  # type: ignore[arg-type]

    assert SECRET not in str(raised.value)


async def test_yavas_davranis_bekledikten_sonra_gorsel_verir() -> None:
    provider = FakeImageProvider("slow", slow_seconds=0.05)

    result = await provider.generate(_request())

    assert content_type_of(result.data) == "image/png"


async def test_takilan_davranis_iptal_edilene_kadar_bekler() -> None:
    task = asyncio.create_task(FakeImageProvider("hang").generate(_request()))

    done, _ = await asyncio.wait([task], timeout=0.1)
    task.cancel()

    assert done == set()
    with pytest.raises(asyncio.CancelledError):
        await task


def test_istek_metni_ve_dosya_repr_de_gorunmez() -> None:
    assert SECRET not in repr(_request())
    assert "gizli-bayt" not in repr(ImageResult(b"\x89PNG gizli-bayt", 1, 2))


@pytest.mark.parametrize(
    ("behavior", "error"), [("reject", ImageRejectedError), ("error", ImageProviderError)]
)
async def test_bekleme_her_davranistan_once_gelir(
    monkeypatch: pytest.MonkeyPatch, behavior: str, error: type[Exception]
) -> None:
    """Geçen süre ölçülmez. Windows'un saati 15,6 ms'lik adımlarla ilerler, 50 ms bazen 47 çıkar."""
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", sleep)

    with pytest.raises(error):
        await FakeImageProvider(behavior, delay=0.05).generate(_request())  # type: ignore[arg-type]

    # Hata beklemeden önce gelseydi liste boş kalırdı.
    assert waits == [0.05]
