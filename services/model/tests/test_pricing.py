"""Maliyet hesabı. Beklenen tutarlar elle hesaplandı, birimi USD mikro-cent."""

from datetime import UTC, datetime, timedelta

import pytest

from model_service.domain.pricing import (
    TokenPrice,
    estimate_input_tokens,
    prices_until,
    token_cost,
    worst_case_cost,
)

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


def _price(
    input_usd: int, output_usd: int, *, cache_write: int | None = None, start: datetime = NOW
) -> TokenPrice:
    """Fiyatlar 1 milyon token için dolar. 1 $ = 100 cent = 100.000.000 mikro-cent."""
    return TokenPrice(
        input_per_mtok=input_usd * 100_000_000,
        output_per_mtok=output_usd * 100_000_000,
        cache_read_per_mtok=None,
        cache_write_per_mtok=cache_write,
        valid_from=start,
    )


def test_giris_ve_cikis_kendi_fiyatiyla_carpilir() -> None:
    # 1.200 x 300 = 360.000 ve 350 x 1.500 = 525.000.
    # contracts/events/examples'taki valid-member-auto.json örneğiyle aynı.
    assert token_cost((1_200, 300_000_000), (350, 1_500_000_000)) == 885_000


def test_kusurat_toplandiktan_sonra_bir_kez_yukari_yuvarlanir() -> None:
    # 0,3 + 0,3 = 0,6 mikro-cent, yani 1. Ayrı ayrı yuvarlansaydı 2 olurdu.
    assert token_cost((1, 300_000), (1, 300_000)) == 1
    assert token_cost((0, 300_000), (0, 300_000)) == 0


def test_buyuk_tutarlar_kurus_kaybetmez() -> None:
    # float 2**53'ten sonra tam sayıları atlar, bu tutar onun üstünde.
    assert token_cost((1_000_000, 9_007_199_254_740_993)) == 9_007_199_254_740_993


def test_en_kotu_durum_en_uzun_cevabi_sayar() -> None:
    # 1.010 x 300 = 303.000 ve 4.096 x 1.500 = 6.144.000.
    assert worst_case_cost(1_010, 4_096, [_price(3, 15)]) == 6_447_000


def test_onbellege_yazma_daha_pahaliysa_giris_onunla_hesaplanir() -> None:
    # 1.000 x 375 = 375.000 ve 100 x 1.500 = 150.000.
    assert worst_case_cost(1_000, 100, [_price(3, 15, cache_write=375_000_000)]) == 525_000


def test_onbellege_yazma_daha_ucuzsa_giris_fiyati_kalir() -> None:
    # 1.000 x 300 = 300.000 ve 100 x 1.500 = 150.000.
    assert worst_case_cost(1_000, 100, [_price(3, 15, cache_write=0)]) == 450_000


def test_birden_fazla_fiyat_varsa_pahalisi_secilir() -> None:
    # 1.000 x 600 = 600.000 ve 100 x 3.000 = 300.000.
    prices = [_price(3, 15), _price(6, 30), _price(1, 2)]
    assert worst_case_cost(1_000, 100, prices) == 900_000


def test_gecmis_ve_cok_ileri_fiyatlar_hesaba_girmez() -> None:
    old = _price(1, 1, start=NOW - timedelta(days=30))
    current = _price(2, 2, start=NOW - timedelta(days=1))
    soon = _price(3, 3, start=NOW + timedelta(minutes=5))
    later = _price(4, 4, start=NOW + timedelta(minutes=6))

    found = prices_until([later, soon, old, current], NOW, NOW + timedelta(minutes=5))

    assert found == (current, soon)


def test_su_an_baslayan_fiyat_gecerlidir() -> None:
    old = _price(1, 1, start=NOW - timedelta(days=1))
    starting = _price(2, 2, start=NOW)

    assert prices_until([old, starting], NOW, NOW) == (starting,)


def test_henuz_baslamamis_fiyat_tek_basina_yetmez() -> None:
    soon = _price(3, 3, start=NOW + timedelta(minutes=1))

    assert prices_until([soon], NOW, NOW + timedelta(minutes=5)) == ()


@pytest.mark.parametrize(
    ("texts", "tokens"),
    [
        # 500 pay + mesaj başına 10 + her 2 bayt için 1.
        (["a" * 1_000], 1_010),
        (["abc"], 512),
        # "ğ" 2 bayttır.
        (["ğ" * 10], 520),
        (["ab", "ab", "ab"], 533),
    ],
)
def test_giris_tokenlari_yuksek_tahmin_edilir(texts: list[str], tokens: int) -> None:
    assert estimate_input_tokens(texts) == tokens
