"""Fiyatın modelin türüne ve geçidine uyması (managed_model.check_price_fits)."""

import pytest

from model_service.domain.managed_model import (
    Gateway,
    KindMismatchError,
    PriceAmounts,
    check_price_fits,
)
from model_service.domain.selection import ModelKind

TOKEN = PriceAmounts(500_000_000, 3_000_000_000, None, None, None, None)
WITH_CACHE = PriceAmounts(300_000_000, 1_500_000_000, 30_000_000, None, None, None)
WITH_LONG = PriceAmounts(
    500_000_000,
    3_000_000_000,
    None,
    None,
    None,
    None,
    long_above_tokens=1000,
    long_input_per_mtok=1,
    long_output_per_mtok=1,
)
WITH_SEARCH = PriceAmounts(
    500_000_000, 3_000_000_000, None, None, None, None, web_search_per_call=1_000_000
)
IMAGE = PriceAmounts(None, None, None, None, "image", 4_000_000)
VIDEO = PriceAmounts(None, None, None, None, "video_second", 1_000_000)


@pytest.mark.parametrize(
    ("kind", "gateway", "amounts"),
    [
        ("text", "litellm", TOKEN),
        ("text", "litellm", WITH_CACHE),
        ("text", "litellm", WITH_LONG),
        ("text", "litellm", WITH_SEARCH),
        ("image", "litellm", TOKEN),
        ("image", "fal", IMAGE),
        ("video", "fal", VIDEO),
    ],
)
def test_uyan_fiyat_kabul_edilir(kind: ModelKind, gateway: Gateway, amounts: PriceAmounts) -> None:
    check_price_fits(kind, gateway, amounts)


@pytest.mark.parametrize(
    ("kind", "gateway", "amounts"),
    [
        ("text", "litellm", IMAGE),
        ("image", "litellm", IMAGE),
        ("image", "fal", TOKEN),
        ("image", "fal", VIDEO),
        ("image", "litellm", WITH_CACHE),
        ("image", "litellm", WITH_LONG),
        ("image", "litellm", WITH_SEARCH),
        ("video", "fal", IMAGE),
        # Tabloda olmayan eşleşmeler hiç fiyat alamaz.
        ("text", "fal", TOKEN),
        ("video", "litellm", TOKEN),
        ("video", "litellm", VIDEO),
    ],
)
def test_uymayan_fiyat_reddedilir(kind: ModelKind, gateway: Gateway, amounts: PriceAmounts) -> None:
    with pytest.raises(KindMismatchError):
        check_price_fits(kind, gateway, amounts)
