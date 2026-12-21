"""Sonuca göre tutarlar (contracts/events/README.md, "Maliyet notları").

Fiyat: giriş 1 milyon token'ı 5 $, görsel çıkışı 30 $. Görselin token'ı 1056, tipik giriş 200
token. Tipik tutar 200 x 5 + 1056 x 30 = 32.680 $/1M, yani 3.268.000 mikro-cent.
"""

import pytest

from media_jobs_service.domain.amounts import NO_USAGE, Amounts, Outcome, Usage, amounts
from media_jobs_service.domain.job import PriceCopy

TOKEN = PriceCopy(
    pricing="token",
    input_per_mtok=500_000_000,
    output_per_mtok=3_000_000_000,
    unit=None,
    unit_price=None,
    expected_output_tokens=1056,
    typical_input_tokens=200,
    estimated_cost=11_193_000,
    typical_cost=3_268_000,
)
UNIT = PriceCopy(
    pricing="unit",
    input_per_mtok=None,
    output_per_mtok=None,
    unit="image",
    unit_price=4_000_000,
    expected_output_tokens=None,
    typical_input_tokens=None,
    estimated_cost=4_000_000,
    typical_cost=4_000_000,
)
UNKNOWN = ("cost_unknown",)
ESTIMATED = ("no_usage_reported",)
FULL = Usage(34, 1449)
# 34 x 5 + 1449 x 30 = 43.640 $/1M.
FULL_COST = 4_364_000
# Yalnızca görsel token'ı geldi: 1449 x 30.
OUTPUT_COST = 4_347_000
# Tipik giriş: 200 x 5.
TYPICAL_INPUT_COST = 100_000


@pytest.mark.parametrize(
    ("outcome", "usage", "expected"),
    [
        ("not_started", NO_USAGE, Amounts(0, 0, None, None, ())),
        ("provider_error", NO_USAGE, Amounts(0, 0, None, None, UNKNOWN)),
        ("timeout", NO_USAGE, Amounts(0, 3_268_000, None, None, UNKNOWN)),
        ("interrupted", NO_USAGE, Amounts(0, 3_268_000, None, None, UNKNOWN)),
        ("rejected", NO_USAGE, Amounts(0, TYPICAL_INPUT_COST, None, None, UNKNOWN)),
        ("completed", FULL, Amounts(FULL_COST, 0, 34, 1449, ())),
        (
            "completed",
            Usage(None, 1449),
            Amounts(4_447_000, 0, 200, 1449, ESTIMATED, usage_estimated=True),
        ),
        (
            "completed",
            Usage(0, 1449),
            Amounts(4_447_000, 0, 200, 1449, ESTIMATED, usage_estimated=True),
        ),
        (
            "completed",
            NO_USAGE,
            Amounts(3_268_000, 0, 200, 1056, ESTIMATED, usage_estimated=True),
        ),
        (
            "completed",
            Usage(34, 0),
            Amounts(3_268_000, 0, 200, 1056, ESTIMATED, usage_estimated=True),
        ),
        ("save_failed", FULL, Amounts(FULL_COST, 0, 34, 1449, ())),
        (
            "save_failed",
            Usage(None, 1449),
            Amounts(OUTPUT_COST, TYPICAL_INPUT_COST, None, 1449, UNKNOWN),
        ),
        ("save_failed", NO_USAGE, Amounts(0, 3_268_000, None, None, UNKNOWN)),
    ],
    ids=[
        "başlamadı",
        "sağlayıcı hatası",
        "süre doldu",
        "kapanışta kesildi",
        "reddedildi",
        "tamamlandı, tam sayım",
        "tamamlandı, giriş yok",
        "tamamlandı, giriş 0",
        "tamamlandı, sayım yok",
        "tamamlandı, çıkış 0",
        "kaydedilemedi, tam sayım",
        "kaydedilemedi, giriş yok",
        "kaydedilemedi, sayım yok",
    ],
)
def test_token_fiyatinda_tutarlar(outcome: Outcome, usage: Usage, expected: Amounts) -> None:
    assert amounts(outcome, TOKEN, usage) == expected


@pytest.mark.parametrize(
    ("outcome", "files", "expected"),
    [
        ("completed", 1, Amounts(4_000_000, 0, None, None, (), unit_count=1)),
        ("completed", 2, Amounts(8_000_000, 0, None, None, (), unit_count=2)),
        ("save_failed", 1, Amounts(4_000_000, 0, None, None, (), unit_count=1)),
        ("rejected", 1, Amounts(0, 0, None, None, UNKNOWN)),
        ("provider_error", 1, Amounts(0, 0, None, None, UNKNOWN)),
        ("timeout", 1, Amounts(0, 4_000_000, None, None, UNKNOWN)),
        ("not_started", 1, Amounts(0, 0, None, None, ())),
    ],
    ids=[
        "tamamlandı",
        "iki dosya",
        "kaydedilemedi",
        "reddedildi",
        "sağlayıcı hatası",
        "süre doldu",
        "başlamadı",
    ],
)
def test_birim_fiyatinda_tutarlar(outcome: Outcome, files: int, expected: Amounts) -> None:
    assert amounts(outcome, UNIT, Usage(34, 1449), files) == expected


@pytest.mark.parametrize("price", [TOKEN, UNIT], ids=["token", "birim"])
@pytest.mark.parametrize("usage", [FULL, Usage(None, 1449), NO_USAGE], ids=["tam", "kısmi", "yok"])
@pytest.mark.parametrize(
    "outcome",
    [
        "completed",
        "save_failed",
        "rejected",
        "provider_error",
        "timeout",
        "interrupted",
        "not_started",
    ],
)
def test_tamamlanmayan_iste_kullanicidan_alinmaz_ve_tahmin_iki_kez_yazilmaz(
    outcome: Outcome, usage: Usage, price: PriceCopy
) -> None:
    result = amounts(outcome, price, usage)
    assert result.cost >= 0
    assert result.platform_cost >= 0
    if outcome == "completed":
        # Tamamlanan işte kullanıcıdan cost düşer, platformun ek tutarı yoktur.
        assert result.platform_cost == 0
    # Tahmini tutar yazılan her hatada bunun nedeni de yazılır.
    if outcome != "completed" and result.platform_cost:
        assert "cost_unknown" in result.cost_notes
