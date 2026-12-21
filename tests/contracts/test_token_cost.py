"""model ve media-jobs token tutarını aynı formülle hesaplıyor mu? İkisi aynı kodu ayrı ayrı
yazıyor (ADR 0007): model tahmini gösterir, media-jobs gerçek tutarı yazar."""

import pytest
from media_jobs_service.domain.pricing import token_cost as media_jobs_token_cost
from model_service.domain.pricing import token_cost as model_token_cost

CASES: list[tuple[tuple[int, int], ...]] = [
    (),
    ((0, 0),),
    ((1, 1),),
    ((1, 999_999),),
    ((999_999, 1),),
    ((1_000_000, 1),),
    ((34, 500_000_000), (1449, 3_000_000_000)),
    ((200, 500_000_000), (1056, 3_000_000_000)),
    ((16_050, 500_000_000), (6240, 4_000_000_000)),
    ((3, 333_333), (7, 142_857), (11, 90_909)),
    ((1, 1), (1, 1), (1, 999_998)),
]


@pytest.mark.parametrize("parts", CASES)
def test_iki_servis_ayni_tutari_bulur(parts: tuple[tuple[int, int], ...]) -> None:
    assert media_jobs_token_cost(*parts) == model_token_cost(*parts)


def test_yuvarlama_toplamda_bir_kez_yukari() -> None:
    # Her parça ayrı yuvarlansaydı 2 çıkardı.
    assert media_jobs_token_cost((1, 1), (1, 1)) == 1
    assert media_jobs_token_cost((1_000_001, 1)) == 2
