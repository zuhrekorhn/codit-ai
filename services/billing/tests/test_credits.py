"""Kullanılabilir kredinin kuralları (contracts/openapi/billing.yaml). Veritabanı yok."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from billing_service.domain.credits import (
    Credits,
    CreditSource,
    Grant,
    Hold,
    to_millicredits,
)
from billing_service.domain.daily_spending import spending_day

NOON = datetime(2026, 12, 19, 12, tzinfo=UTC)


def _grant(source: CreditSource, remaining: int, days: int | None = None) -> Grant:
    expires_at = None if days is None else NOON + timedelta(days=days)
    return Grant(uuid.uuid4(), source, remaining, NOON, expires_at)


def _hold(amount: int, *, is_free: bool) -> Hold:
    return Hold(uuid.uuid4(), is_free, amount)


def test_hic_kredi_yoksa_hepsi_sifirdir() -> None:
    credits_ = Credits()

    assert (credits_.available, credits_.available_paid, credits_.reserved) == (0, 0, 0)
    assert credits_.next_to_expire is None


def test_acik_rezervler_kullanilabilir_krediden_duser() -> None:
    credits_ = Credits(
        (_grant("trial", 500_000), _grant("pack", 100_000)),
        (_hold(20_000, is_free=True), _hold(30_000, is_free=False)),
    )

    assert (credits_.available, credits_.reserved) == (550_000, 50_000)


@pytest.mark.parametrize(
    ("holds", "paid"),
    [
        ((), 100),
        # Ücretsiz mesaj hoş geldin kredisinden karşılanır.
        ((_hold(50, is_free=True),), 100),
        # Hoş geldin kredisini aşan 20, ücretli krediden düşer.
        ((_hold(70, is_free=True),), 80),
        ((_hold(30, is_free=False),), 70),
        ((_hold(70, is_free=True), _hold(30, is_free=False)), 50),
    ],
    ids=["rezerv yok", "ücretsiz", "hoş geldini aşan ücretsiz", "ücretli", "ikisi birden"],
)
def test_ucretli_kredi_hos_geldin_kredisinden_ayri_hesaplanir(
    holds: tuple[Hold, ...], paid: int
) -> None:
    credits_ = Credits((_grant("trial", 50), _grant("adjustment", 100)), holds)

    assert credits_.available_paid == paid


def test_kredi_eksi_gorunmez() -> None:
    credits_ = Credits((_grant("pack", 10),), (_hold(25, is_free=False),))

    assert (credits_.available, credits_.available_paid) == (0, 0)


def test_suresi_en_erken_dolan_kredi_bulunur() -> None:
    soon = _grant("pack", 5, days=3)
    used_up = _grant("pack", 0, days=1)
    credits_ = Credits((_grant("trial", 500), _grant("pack", 9, days=30), used_up, soon))

    assert credits_.next_to_expire == soon


def test_geri_almada_ucretli_mesaja_ayrilan_kredi_yerinde_kalir() -> None:
    welcome, given = _grant("trial", 50), _grant("adjustment", 100)
    credits_ = Credits((welcome, given), (_hold(30, is_free=False),))

    # Ücretli mesajın 30'u yalnızca elle verilen krediden karşılanabilir.
    assert credits_.revocable(given.id) == 70
    assert credits_.revocable(welcome.id) == 50


def test_geri_almada_ucretsiz_mesaja_ayrilan_kredi_yerinde_kalir() -> None:
    welcome, given = _grant("trial", 50), _grant("adjustment", 10)
    credits_ = Credits((welcome, given), (_hold(40, is_free=True),))

    assert credits_.revocable(given.id) == 10
    assert credits_.revocable(welcome.id) == 20


def test_hesapta_olmayan_kredi_geri_alinamaz() -> None:
    credits_ = Credits((_grant("adjustment", 10),))

    assert credits_.revocable(uuid.uuid4()) == 0


@pytest.mark.parametrize(
    ("cost", "millicredits"), [(0, 0), (1, 1), (99, 1), (100, 1), (101, 2), (4_400, 44)]
)
def test_maliyet_milikrediye_yukari_yuvarlanir(cost: int, millicredits: int) -> None:
    assert to_millicredits(cost) == millicredits


def test_gun_istanbul_saatine_gore_degisir() -> None:
    before_midnight = datetime(2026, 12, 19, 20, 59, 59, tzinfo=UTC)

    assert spending_day(before_midnight).isoformat() == "2026-12-19"
    assert spending_day(before_midnight + timedelta(seconds=1)).isoformat() == "2026-12-20"
