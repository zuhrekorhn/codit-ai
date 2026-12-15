"""Ücretsiz hakkın kuralları."""

from datetime import UTC, datetime

from account_service.domain.trial import TrialLimits, TrialUsage, day_start, messages_remaining

LIMITS = TrialLimits(per_device=1, per_ip=10, total=200)


def test_en_dar_sinir_gecerlidir() -> None:
    assert messages_remaining(LIMITS, TrialUsage(device=0, ip=0, total=0)) == 1
    assert messages_remaining(LIMITS, TrialUsage(device=1, ip=1, total=1)) == 0
    assert messages_remaining(LIMITS, TrialUsage(device=0, ip=10, total=10)) == 0
    assert messages_remaining(LIMITS, TrialUsage(device=0, ip=0, total=200)) == 0


def test_sinir_sonradan_dusurulurse_hak_eksiye_inmez() -> None:
    assert messages_remaining(LIMITS, TrialUsage(device=3, ip=3, total=3)) == 0


def test_hak_istanbul_saatiyle_gece_yarisi_yenilenir() -> None:
    # 15 Aralık 20.59 UTC, İstanbul'da 23.59'dur. Bir dakika sonra yeni gün başlar.
    midnight = datetime(2026, 12, 15, 21, 0, tzinfo=UTC)

    assert day_start(datetime(2026, 12, 15, 20, 59, tzinfo=UTC)) == datetime(
        2026, 12, 14, 21, 0, tzinfo=UTC
    )
    assert day_start(midnight) == midnight
