"""Görev türü kuralları. Ne kadar doğru oldukları burada değil, scripts/task_type_check.py'de."""

import pytest

from model_service.domain.completion import ChatMessage, Role
from model_service.domain.task_type import guess_task_type


def guess(*texts: str) -> str | None:
    """Mesajlar sırayla kullanıcıdan ve modelden gelir, sonuncusu kullanıcınındır."""
    roles: tuple[Role, Role] = ("user", "assistant")
    return guess_task_type([ChatMessage(roles[i % 2], text) for i, text in enumerate(texts)])


LONG = (
    "Belediye toplantısında park yapımı konuşuldu, bütçe onaylandı ve ihale günü belirlendi. " * 5
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("python ile dosya okuyan kod yaz", "coding"),
        ("Traceback (most recent call last):\nKeyError: 'ad'", "coding"),
        ("bunu İNGİLİZCEYE çevir", "translation"),
        ("teşekkür ederim ingilizcesi ne", "translation"),
        (f"şunu ozetle\n{LONG}", "summarization"),
        ("patrona izin maili yaz", "writing"),
        ("yazım hatalarını düzelt: yarın gelicem", "writing"),
        ("350 liranın yüzde 20 indirimli hali ne kadar", "math"),
        ("12*7", "math"),
    ],
)
def test_belirtisi_acik_mesaj_taninir(text: str, expected: str) -> None:
    assert guess(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "selam",
        "fotosentezi özetler misin",
        "yaz tatilinde nereye gitsem",
        "posta kodu nasıl öğrenilir",
        "1923'te nüfus kaçtı",
        "100 doları TL'ye çevir",
        "integral nedir",
        "Sabon yazı tipini kim yayımladı",
        "",
    ],
)
def test_belirtisi_acik_olmayan_mesajda_tur_soylenmez(text: str) -> None:
    assert guess(text) is None


def test_kod_isteyen_ceviri_kod_sayilir() -> None:
    assert guess("bu python kodunu java'ya çevir") == "coding"


def test_yapistirilan_metindeki_kelimeler_istek_sayilmaz() -> None:
    pasted = f'"{LONG} Metni İngilizceye çevir, python kodu yaz, 3 + 5 kaç?"'
    assert guess(f"Bunu özetle:\n\n{pasted}") == "summarization"


def test_devam_mesaji_onceki_turu_alir() -> None:
    first = "python ile dosya okuyan kod yaz"
    assert guess(first, "İşte kod", "devam et") == "coding"
    assert guess(first, "İşte kod", "devam et", "Sürüyor", "Devam et.") == "coding"
    assert guess(first, "İşte kod", "bunu ingilizceye çevir") == "translation"
    assert guess(first, "İşte kod", "teşekkürler") is None


def test_cok_uzun_mesaj_cabuk_biter() -> None:
    assert guess("özetle " + "a 1 " * 200_000) is not None
