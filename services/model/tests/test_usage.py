"""Biten cevabın token sayıları ve gerçek maliyeti. Tutarlar elle hesaplandı, USD mikro-cent."""

import dataclasses
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from model_service.domain.managed_model import Price, PriceAmounts
from model_service.domain.pricing import LongInputPrice, TokenPrice, price_at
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


def test_arama_ucreti_tokenlara_eklenir() -> None:
    price = dataclasses.replace(_price(), web_search_per_call=1_000_000)

    assert usage_cost(TokenUsage(9, 22, web_search_calls=2), price) == 2_035_700


def test_dusunme_tokenlari_maliyete_ikinci_kez_eklenmez() -> None:
    # 22 çıkışın 15'i düşünme. Tutar, düşünme hiç bildirilmeseydi çıkacak tutarla aynıdır.
    assert usage_cost(TokenUsage(9, 22, reasoning_tokens=15), _price()) == 35_700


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


# gpt-6.2-sol'un OpenAI'daki fiyatı (17 Aralık 2026). Giriş 2 $, çıkış 10 $, önbellekten okuma
# 0,10 $, yazma 2,50 $. Giriş 272.000 token'ı geçince 4 $, 15 $, 0,20 $ ve 5 $.
SOL = TokenPrice(
    200_000_000,
    1_000_000_000,
    10_000_000,
    250_000_000,
    NOW,
    LongInputPrice(272_000, 400_000_000, 1_500_000_000, 20_000_000, 500_000_000),
)


@pytest.mark.parametrize(
    ("usage", "cost"),
    [
        # 272.000 x 200 = 54.400.000 ve 1.000 x 1.000 = 1.000.000.
        (TokenUsage(272_000, 1_000), 55_400_000),
        # 272.001 x 400 = 108.800.400 ve 1.000 x 1.500 = 1.500.000.
        (TokenUsage(272_001, 1_000), 110_300_400),
        # Sınıra önbellek de sayılır. Kalan 50.000 x 400 = 20.000.000, okunan 200.000 x 20 =
        # 4.000.000, yazılan 50.000 x 500 = 25.000.000, çıkış 1.500.000.
        (TokenUsage(300_000, 1_000, 200_000, 50_000), 50_500_000),
    ],
)
def test_sinirin_ustunde_butun_tokenlar_zamli_fiyatla_hesaplanir(
    usage: TokenUsage, cost: int
) -> None:
    assert usage_cost(usage, SOL) == cost


def test_zamli_onbellek_fiyati_yoksa_zamli_giris_fiyati_kullanilir() -> None:
    # 300.000 x 400 = 120.000.000. Normal önbellek fiyatına dönülmez.
    long = LongInputPrice(272_000, 400_000_000, 1_500_000_000, None, None)
    price = dataclasses.replace(SOL, long_input=long)

    assert usage_cost(TokenUsage(300_000, 0, 200_000, 50_000), price) == 120_000_000


def test_katalogdaki_fiyat_onbellek_ve_uzun_giris_fiyatlarini_da_tasir() -> None:
    amounts = PriceAmounts(1, 2, 3, 4, None, None, 5, 6, 7, 8, 9)
    price = Price(uuid.UUID(int=1), uuid.UUID(int=2), amounts, NOW, uuid.UUID(int=3), NOW)

    assert price.for_tokens() == TokenPrice(1, 2, 3, 4, NOW, LongInputPrice(5, 6, 7, 8, 9))
