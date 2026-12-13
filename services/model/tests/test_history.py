"""Geçmişin kırpılması. Beklenen sayılar elle hesaplandı.

"abcd" mesajı 12 token sayılır (10 + 4 bayt / 2), sistem promptunun payı 500'dür.
"""

import pytest

from model_service.domain.history import ContextTooLongError, messages_to_drop


@pytest.mark.parametrize(
    ("limit", "dropped"),
    [
        # Beş mesajın hepsi: 500 + 5 x 12.
        (560, 0),
        # Bir token eksik kalınca en eski soru ve cevabı birlikte çıkar: 500 + 3 x 12.
        (559, 2),
        (536, 2),
        # Yalnızca son soru: 500 + 12.
        (535, 4),
        (512, 4),
    ],
)
def test_en_eski_sorular_cevaplariyla_birlikte_cikar(limit: int, dropped: int) -> None:
    assert messages_to_drop(["abcd"] * 5, limit) == dropped


def test_gereginden_fazla_mesaj_cikmaz() -> None:
    # İlk çift 2.020 token. O çıkınca kalanlar 500 + 3 x 12 = 536 olur ve sığar.
    texts = ["a" * 2_000, "b" * 2_000, "abcd", "abcd", "abcd"]

    assert messages_to_drop(texts, 600) == 2


@pytest.mark.parametrize("texts", [["abcd"], ["abcd"] * 3])
def test_son_soru_tek_basina_sigmiyorsa_kirpma_ise_yaramaz(texts: list[str]) -> None:
    with pytest.raises(ContextTooLongError):
        messages_to_drop(texts, 511)
