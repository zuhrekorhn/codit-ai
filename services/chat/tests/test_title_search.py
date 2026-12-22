"""Başlık aramasının harf kuralları."""

import unicodedata

import pytest

from chat_service.domain.title_search import has_words, words_of


@pytest.mark.parametrize(
    ("title", "query"),
    [
        ("İSTANBUL gezisi", "istanbul"),
        ("istanbul gezisi", "İSTANBUL"),
        ("Isparta gülü", "ısparta"),
        ("ışık hızı", "IŞIK"),
        ("api anahtarı", "API"),
        ("Günlük plan", "gunluk"),
        ("Gunluk plan", "günlük"),
        (unicodedata.normalize("NFD", "Çığ düşmesi"), "çığ"),
        ("\U0001d400nkara", "ankara"),
        ("Yemek planı: hafta sonu", "hafta yemek"),
        ("Muhasebe", "hase"),
    ],
)
def test_eslesir(title: str, query: str) -> None:
    assert has_words(title, words_of(query))


@pytest.mark.parametrize("query", ["izmir", "istanbul izmir"])
def test_butun_kelimeler_gecmiyorsa_eslesmez(query: str) -> None:
    assert not has_words("İstanbul gezisi", words_of(query))


@pytest.mark.parametrize("query", ["   ", "\u0301", ""])
def test_aranacak_harf_kalmayabilir(query: str) -> None:
    assert words_of(query) == ()
