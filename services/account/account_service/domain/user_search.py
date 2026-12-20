"""Yöneticinin yazdığı arama metni: ad, e-posta ya da kimlik."""

import uuid
from dataclasses import dataclass

# Daha kısa metin neredeyse herkesi bulurdu.
MIN_LENGTH = 2

# Türkçe i harfleri tek harfe iner: "ışık", "IŞIK" ve "Işık" aynı sonucu verir.
DOTTED_I = str.maketrans("İIı", "iii")
# Keycloak'ın aramasında özel anlamı olan işaretler.
_SPECIAL = str.maketrans("", "", '*"')


class SearchTooShortError(ValueError):
    """Aranacak bir kelime kalmadı ya da metin çok kısa."""


@dataclass(frozen=True)
class UserSearch:
    """Bulunan kişi bütün kelimeleri taşır. Metin bir kimlikse yalnızca onun sahibi aranır."""

    words: tuple[str, ...]
    id: uuid.UUID | None = None


def parse_search(text: str) -> UserSearch:
    words = tuple(text.translate(_SPECIAL).translate(DOTTED_I).lower().split())
    if sum(len(word) for word in words) < MIN_LENGTH:
        raise SearchTooShortError
    if len(words) == 1:
        try:
            return UserSearch(words, uuid.UUID(words[0]))
        except ValueError:
            pass
    return UserSearch(words)
