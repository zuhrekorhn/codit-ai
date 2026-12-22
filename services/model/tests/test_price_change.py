"""Listedeki fiyatın kendiliğinden kaydedilip kaydedilmeyeceği (domain/price_change.py)."""

import dataclasses
from datetime import timedelta
from typing import Any

import pytest

from model_service.domain.managed_model import PriceAmounts
from model_service.domain.price_change import ASK_AFTER, PriceCase, after_check, first_look

PRICE = PriceAmounts(
    input_per_mtok=100,
    output_per_mtok=500,
    cache_read_per_mtok=10,
    cache_write_per_mtok=125,
    unit=None,
    unit_price=None,
    long_above_tokens=272_000,
    long_input_per_mtok=200,
    long_output_per_mtok=750,
    long_cache_read_per_mtok=20,
    long_cache_write_per_mtok=250,
    web_search_per_call=1000,
)
PLAIN = PriceAmounts(100, 500, None, None, None, None)
LONG = {"long_above_tokens": 272_000, "long_input_per_mtok": 200, "long_output_per_mtok": 750}
SOON = timedelta(hours=1)


def _changed(price: PriceAmounts = PRICE, **changes: Any) -> PriceAmounts:
    return dataclasses.replace(price, **changes)


def _case(listed: PriceAmounts, current: PriceAmounts = PRICE, **changes: Any) -> PriceCase:
    return PriceCase(
        **{"current": current, "listed": listed, "was_same": True, "confirmed": current, **changes}
    )


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, "same"),
        ({"input_per_mtok": 80}, "apply"),
        # Tam iki kat ve tam yarı olağandır, bir fazlası değildir.
        ({"input_per_mtok": 200}, "apply"),
        ({"input_per_mtok": 201}, "check"),
        ({"output_per_mtok": 250}, "apply"),
        ({"output_per_mtok": 249}, "check"),
        ({"output_per_mtok": 0}, "check"),
        # Diğer ücretler de tek tek ölçülür.
        ({"cache_read_per_mtok": 21}, "check"),
        ({"long_cache_write_per_mtok": 501}, "check"),
        ({"web_search_per_call": 2001}, "check"),
        # Kaybolan önbellek ücreti yerine giriş ücreti alınırdı.
        ({"cache_read_per_mtok": None}, "check"),
        ({"web_search_per_call": None}, "check"),
        ({"long_above_tokens": 128_000}, "check"),
    ],
)
def test_olagan_degisiklik_kaydedilir_digerinde_ikinci_kaynaga_bakilir(
    changes: dict[str, Any], expected: str
) -> None:
    assert first_look(_case(_changed(**changes))) == expected


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        # Bugün önbellekten okunan token giriş ücretiyle hesaplanıyor.
        ({"cache_write_per_mtok": 125}, "apply"),
        ({"cache_read_per_mtok": 10}, "check"),
        # Uzun girişe bugün zam uygulanmıyor.
        (LONG, "apply"),
        (LONG | {"long_input_per_mtok": 201}, "check"),
        ({"web_search_per_call": 1000}, "check"),
    ],
)
def test_yeni_eklenen_ucret_bugun_alinanla_karsilastirilir(
    changes: dict[str, Any], expected: str
) -> None:
    assert first_look(_case(_changed(PLAIN, **changes), current=PLAIN)) == expected


def test_bedava_kalan_ucret_olagandir() -> None:
    free_cache = _changed(cache_read_per_mtok=0)

    assert first_look(_case(_changed(free_cache, input_per_mtok=90), current=free_cache)) == "apply"


def test_art_arda_kucuk_artislar_toplamda_sinirda_durur() -> None:
    current = _changed(input_per_mtok=190)
    listed = _changed(input_per_mtok=300)

    assert first_look(_case(listed, current=current)) == "apply"
    assert first_look(_case(listed, current=current, confirmed=PRICE)) == "check"


def test_yoneticinin_farkli_girdigi_fiyat_kendiliginden_degismez() -> None:
    listed = _changed(input_per_mtok=110)

    assert first_look(_case(listed, was_same=False)) == "ask"
    # Yönetici ileri tarihli bir fiyat girdiyse ona da dokunulmaz.
    assert first_look(_case(listed, upcoming=_changed(input_per_mtok=120))) == "ask"
    # Az önce kaydedilen fiyat henüz başlamadıysa ikinci kez kaydedilmez.
    assert first_look(_case(listed, upcoming=listed)) == "same"


def test_reddedilen_fiyat_liste_degisene_kadar_sorulmaz() -> None:
    rejected = _changed(input_per_mtok=1000)

    assert first_look(_case(rejected, rejected=rejected)) == "ignore"
    assert first_look(_case(_changed(input_per_mtok=900), rejected=rejected)) == "check"


@pytest.mark.parametrize(
    ("second", "expected"),
    [
        ({"input_per_mtok": 1000}, "apply"),
        # Değişmeyen bir ücretin orada yazmaması ya da farklı olması engel değildir.
        ({"input_per_mtok": 1000, "cache_read_per_mtok": None}, "apply"),
        ({}, "wait"),
        ({"input_per_mtok": 1001}, "wait"),
        ({"input_per_mtok": 1000, "output_per_mtok": 501}, "wait"),
        (None, "wait"),
    ],
)
def test_ikinci_kaynak_ayni_tutari_soylerse_kaydedilir(
    second: dict[str, Any] | None, expected: str
) -> None:
    case = _case(_changed(input_per_mtok=1000))
    price = None if second is None else _changed(**second)

    assert after_check(case, price, SOON) == expected


def test_kaybolan_ucreti_ikinci_kaynak_dogrulayamaz() -> None:
    without = _changed(cache_read_per_mtok=None)

    assert after_check(_case(without), without, SOON) == "wait"


def test_bir_gun_dogrulanmayan_fiyat_sorulur() -> None:
    case = _case(_changed(input_per_mtok=1000))

    assert after_check(case, None, ASK_AFTER - timedelta(seconds=1)) == "wait"
    assert after_check(case, None, ASK_AFTER) == "ask"
    assert after_check(case, case.listed, ASK_AFTER) == "apply"
