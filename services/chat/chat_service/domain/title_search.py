"""Sohbet başlığında arama. Harflerin büyüğü, küçüğü ve işaretleri fark etmez."""

import unicodedata


def words_of(text: str) -> tuple[str, ...]:
    return tuple(_plain(text).split())


def has_words(title: str, words: tuple[str, ...]) -> bool:
    """Her kelime başlığın bir yerinde geçiyor mu? Kelimenin başı ya da ortası da yeter."""
    plain = _plain(title)
    return all(word in plain for word in words)


def _plain(text: str) -> str:
    """İ, I, ı ve i aynı harf olur, "gunluk" da "günlük" olarak bulunur.

    Türkçe kural tam uygulansaydı "API" yazan "api" başlığını bulamazdı.
    """
    # İlk sadeleştirme süslü harfleri düz harfe çevirir, küçültme onlarda da işe yarasın diye.
    folded = unicodedata.normalize("NFKD", unicodedata.normalize("NFKD", text).casefold())
    return "".join(char for char in folded if not unicodedata.combining(char)).replace("ı", "i")
