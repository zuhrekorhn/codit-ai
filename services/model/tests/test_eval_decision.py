"""Soru setinde kazanma kuralının testleri."""

import pytest

from model_service.domain.eval_decision import challenger_wins


@pytest.mark.parametrize(
    ("scored", "read", "wins"),
    [
        (11, 0, True),
        (10, 11, False),
        (0, 12, True),
        (11, -11, True),
        (11, -12, False),
        (-11, 12, False),
        (-10, 12, True),
    ],
)
def test_aday_yalnizca_yazili_farkla_kazanir(scored: int, read: int, wins: bool) -> None:
    assert challenger_wins(scored, read, 12) is wins


def test_set_kendi_okuma_farkini_kullanir() -> None:
    assert not challenger_wins(0, 12, 13)
    assert challenger_wins(0, 13, 13)
