"""Biten cevabın maliyeti hangi krediden düşer? Veritabanı yok."""

import random
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from billing_service.domain.credits import Credits, CreditSource, Grant, Hold
from billing_service.domain.job_result import JobResult

NOON = datetime(2026, 12, 19, 12, tzinfo=UTC)


def _grant(source: CreditSource, remaining: int, hours: int | None = None) -> Grant:
    """hours saat sonra süresi dolar. Eksiyse dolmuştur, None ise süresizdir."""
    expires_at = None if hours is None else NOON + timedelta(hours=hours)
    return Grant(uuid.uuid4(), source, remaining, NOON - timedelta(days=9), expires_at)


def _settle(
    cost: int, *grants: Grant, is_free: bool = False, holds: tuple[Hold, ...] = ()
) -> tuple[list[int], int]:
    """Her krediden düşen tutar, verilen sırayla, ve açıkta kalan."""
    result = Credits(grants, holds).settle(cost, is_free=is_free, as_of=NOON)
    spent = dict(result.spent)
    assert 0 not in spent.values()
    return [spent.get(grant.id, 0) for grant in grants], result.uncovered


def test_ucretli_mesaj_hos_geldin_kredisine_en_son_gecer() -> None:
    grants = _grant("trial", 50), _grant("pack", 30)

    assert _settle(20, *grants) == ([0, 20], 0)
    assert _settle(40, *grants) == ([10, 30], 0)


def test_ucretsiz_mesaj_once_hos_geldin_kredisini_harcar() -> None:
    grants = _grant("adjustment", 30), _grant("trial", 50)

    assert _settle(60, *grants, is_free=True) == ([10, 50], 0)


def test_suresi_en_erken_dolan_once_suresiz_olan_en_son_harcanir() -> None:
    grants = _grant("pack", 10), _grant("pack", 10, hours=48), _grant("pack", 10, hours=24)

    assert _settle(15, *grants) == ([0, 5, 10], 0)


def test_kredi_yetmezse_fark_platforma_kalir() -> None:
    assert _settle(100, _grant("trial", 30), _grant("pack", 20)) == ([30, 20], 50)


def test_maliyet_sifirsa_kredi_dusmez() -> None:
    assert _settle(0, _grant("pack", 20)) == ([0], 0)


def test_baska_cevaba_ayrilan_krediye_dokunulmaz() -> None:
    paid, free = Hold(uuid.uuid4(), False, 25), Hold(uuid.uuid4(), True, 45)
    grants = _grant("trial", 50), _grant("pack", 30)

    # Ücretli cevaba ayrılan 25, hoş geldin kredisinden karşılanamaz. Paketten yalnızca 5 düşer.
    assert _settle(40, *grants, holds=(paid,)) == ([35, 5], 0)
    assert _settle(40, *grants, holds=(paid, free)) == ([5, 5], 30)


def test_cevap_surerken_suresi_dolan_kredi_once_harcanir() -> None:
    welcome, expired = _grant("trial", 150), _grant("adjustment", 50, hours=-1)
    # Bu cevap, kredinin süresi dolduktan sonra başladı. Yalnızca hoş geldin kredisini kullanabilir.
    other = Hold(uuid.uuid4(), True, 50)

    spent = _settle(200, welcome, expired, is_free=True, holds=(other,))

    assert spent == ([100, 50], 50)


def test_ayirdigi_kadar_tutan_cevap_hic_acik_birakmaz() -> None:
    """Rastgele kredi, rezerv ve bitiş dizileri. Açık, ayrılan kredinin yenmesi demektir."""
    rng = random.Random(318)  # noqa: S311 (deneme verisi, sır değil)
    settled = 0
    for _ in range(1_500):
        now = NOON
        grants: list[Grant] = []
        open_: dict[uuid.UUID, tuple[Hold, datetime]] = {}
        for _ in range(25):
            now += timedelta(hours=1)
            live = tuple(g for g in grants if g.expires_at is None or g.expires_at > now)
            action = rng.choice(["grant", "open", "open", "settle"])
            if action == "grant":
                source: CreditSource = rng.choice(["trial", "adjustment", "pack"])
                ends = None if source == "trial" else now + timedelta(hours=rng.randint(1, 12))
                grants.append(Grant(uuid.uuid4(), source, rng.randint(1, 20), now, ends))
            elif action == "open":
                credits_ = Credits(live, tuple(hold for hold, _ in open_.values()))
                amount = rng.randint(1, 12)
                if amount <= credits_.available:
                    hold = Hold(uuid.uuid4(), amount > credits_.available_paid, amount)
                    open_[hold.id] = hold, now
            elif open_:
                hold, opened_at = open_.pop(rng.choice(list(open_)))
                usable = tuple(
                    g for g in grants if g.expires_at is None or g.expires_at > opened_at
                )
                # Her dört cevaptan biri tahminini aşar.
                is_over = rng.random() < 0.25
                cost = hold.amount + rng.randint(1, 30) if is_over else rng.randint(0, hold.amount)
                others = tuple(other for other, _ in open_.values())
                result = Credits(usable, others).settle(cost, is_free=hold.is_free, as_of=now)
                spent = dict(result.spent)
                grants = [replace(g, remaining=g.remaining - spent.get(g.id, 0)) for g in grants]
                assert all(grant.remaining >= 0 for grant in grants)
                assert result.total + result.uncovered == cost
                assert is_over or result.uncovered == 0
                settled += 1
    assert settled > 3_000


@pytest.mark.parametrize(
    ("cost_unknown", "was_cancelled", "counted"),
    [(False, False, 30), (True, False, 100), (True, True, 30)],
    ids=["tutar belli", "tutar bilinmiyor", "iptal edilmiş"],
)
def test_frende_sayilan_tutar(cost_unknown: bool, was_cancelled: bool, counted: int) -> None:
    now = datetime.now(UTC)
    result = JobResult("chat", uuid.uuid4(), uuid.uuid4(), None, False, 20, 10, cost_unknown, now)

    assert result.counted_cost(100, was_cancelled=was_cancelled) == counted
