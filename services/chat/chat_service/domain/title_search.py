"""Aramada karşılaştırma. Harflerin büyüğü, küçüğü ve işaretleri fark etmez."""

import re
import unicodedata

# Türkçedeki ve Avrupa dillerindeki işaretler. Uzun mesajda tek seferde silinirler.
_COMMON_MARKS = re.compile("[\u0300-\u036f]+")
_NOT_ASCII = re.compile("[^\x00-\x7f]+")


def words_of(text: str) -> tuple[str, ...]:
    return tuple(plain(text).split())


def has_words(text: str, words: tuple[str, ...]) -> bool:
    """Her kelime metnin bir yerinde geçiyor mu? Kelimenin başı ya da ortası da yeter."""
    plain_text = plain(text)
    return all(word in plain_text for word in words)


def plain(text: str) -> str:
    """İ, I, ı ve i aynı harf olur, "gunluk" da "günlük" olarak bulunur.

    Türkçe kural tam uygulansaydı "API" yazan "api" başlığını bulamazdı.
    """
    # İlk sadeleştirme süslü harfleri düz harfe çevirir, küçültme onlarda da işe yarasın diye.
    folded = unicodedata.normalize("NFKD", unicodedata.normalize("NFKD", text).casefold())
    text = _COMMON_MARKS.sub("", folded).replace("ı", "i")
    # Diğer dillerin işaretleri yalnızca ASCII dışında kalan harflerde aranır.
    return _NOT_ASCII.sub(_without_marks, text)


def _without_marks(found: re.Match[str]) -> str:
    return "".join(char for char in found[0] if not unicodedata.combining(char))
