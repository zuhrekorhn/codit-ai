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


def test_asan_miktar_parcanin_katina_yuvarlanir() -> None:
    # Toplam 500 + 2.020 + 3 x 12 = 2.556 token.
    texts = ["a" * 2_000, "b" * 2_000, "abcd", "abcd", "abcd"]

    # Aşan 1.946, parça 76. Yuvarlanınca 1.976 olur, 2.020'lik ilk çift yeter.
    assert messages_to_drop(texts, 610) == 2
    # Aşan 1.956, parça 75. Yuvarlanınca 2.025 olur, ikinci çift de çıkar.
    assert messages_to_drop(texts, 600) == 4


def test_uzayan_sohbetin_basi_seyrek_degisir() -> None:
    # Her mesaj 100 token, sınır 8.000, parça 1.000.
    turns = [["a" * 180] * (2 * number + 1) for number in range(38, 138)]
    drops = [messages_to_drop(texts, 8_000) for texts in turns]

    sent = [len(texts) - out for texts, out in zip(turns, drops, strict=True)]
    assert all(500 + 100 * count <= 8_000 for count in sent)
    # 100 soruda baş yaklaşık her 5 soruda bir değişir ve hiç geri gitmez.
    assert drops == sorted(drops)
    assert len(set(drops)) == 20


@pytest.mark.parametrize("limit", [500, 505, 511])
def test_cok_dar_sinirda_da_ayni_hata_doner(limit: int) -> None:
    with pytest.raises(ContextTooLongError):
        messages_to_drop(["abcd"] * 5, limit)


def test_sinir_eksiyse_ayni_hata_doner() -> None:
    with pytest.raises(ContextTooLongError):
        messages_to_drop(["abcd"] * 5, -20)


@pytest.mark.parametrize("texts", [["abcd"], ["abcd"] * 3])
def test_son_soru_tek_basina_sigmiyorsa_kirpma_ise_yaramaz(texts: list[str]) -> None:
    with pytest.raises(ContextTooLongError):
        messages_to_drop(texts, 511)
