"""Biten cevabın token sayıları ve gerçek maliyeti. Tutarlar elle hesaplandı, USD mikro-cent."""

from datetime import UTC, datetime, timedelta

import pytest

from model_service.domain.pricing import TokenPrice, price_at
from model_service.domain.usage import TokenUsage, count_interrupted, usage_cost

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


def _price(
    *, cache_read: int | None = None, cache_write: int | None = None, start: datetime = NOW
) -> TokenPrice:
    """1 milyon token için giriş 3 $, çıkış 15 $."""
    return TokenPrice(
        input_per_mtok=300_000_000,
        output_per_mtok=1_500_000_000,
        cache_read_per_mtok=cache_read,
        cache_write_per_mtok=cache_write,
        valid_from=start,
    )


def test_onbelleksiz_cevap_giris_ve_cikis_fiyatiyla_hesaplanir() -> None:
    # 9 x 300 = 2.700 ve 22 x 1.500 = 33.000.
    assert usage_cost(TokenUsage(9, 22), _price()) == 35_700


def test_onbellek_tokenlari_giristen_dusulur_ve_kendi_fiyatiyla_hesaplanir() -> None:
    # Giriş 1.000: 600'ü önbellekten okundu, 300'ü yazıldı, kalan 100.
    # 100 x 300 + 600 x 30 + 300 x 375 + 10 x 1.500 = 30.000 + 18.000 + 112.500 + 15.000.
    price = _price(cache_read=30_000_000, cache_write=375_000_000)
    usage = TokenUsage(1_000, 10, cached_input_tokens=600, cache_write_tokens=300)

    assert usage_cost(usage, price) == 175_500


def test_onbellek_fiyati_yoksa_giris_fiyati_kullanilir() -> None:
    # 1.000 x 300 = 300.000 ve 10 x 1.500 = 15.000.
    usage = TokenUsage(1_000, 10, cached_input_tokens=600, cache_write_tokens=300)

    assert usage_cost(usage, _price()) == 315_000


def test_sifir_onbellek_fiyati_bos_sayilmaz() -> None:
    # Ücretsiz önbellek: yalnızca 400 x 300 = 120.000.
    usage = TokenUsage(1_000, 0, cached_input_tokens=600)

    assert usage_cost(usage, _price(cache_read=0)) == 120_000


def test_tutarsiz_onbellek_sayisi_maliyeti_dusurmez() -> None:
    # Sağlayıcı girişten çok önbellek bildirdi. Kalan giriş eksi olamaz: 150 x 30 = 4.500.
    usage = TokenUsage(100, 0, cached_input_tokens=150)

    assert usage_cost(usage, _price(cache_read=30_000_000)) == 4_500


@pytest.mark.parametrize(
    ("texts", "output", "expected"),
    [
        # Her 4 bayt 1 token, kusur atılır. "ğ" 2 bayttır.
        (["a" * 400, "a" * 7], "ğ" * 6, TokenUsage(101, 3)),
        (["abcd"], "", TokenUsage(1, 0)),
        (["abc"], "abc", TokenUsage(0, 0)),
    ],
)
def test_yarida_kesilen_cevapta_tokenlar_az_sayilir(
    texts: list[str], output: str, expected: TokenUsage
) -> None:
    assert count_interrupted(texts, output) == expected


def test_istek_anindaki_fiyat_bulunur() -> None:
    old = _price(start=NOW - timedelta(days=2))
    current = _price(start=NOW)
    planned = _price(start=NOW + timedelta(seconds=1))

    assert price_at([planned, current, old], NOW) == current


def test_henuz_fiyati_baslamamis_modelin_fiyati_yoktur() -> None:
    assert price_at([_price(start=NOW + timedelta(seconds=1))], NOW) is None
