"""Panelin yöneticileri."""

import uuid
from dataclasses import dataclass

# Türkçede "ç" "c"den, "ı" "h"den sonra gelir. Küçük harfe çevirirken de İ ile I ayrılır.
_ALPHABET = "abcçdefgğhıijklmnoöpqrsştuüvwxyz"
_LOWER = str.maketrans({"İ": "i", "I": "ı"})


@dataclass(frozen=True)
class Admin:
    # Siteye hiç girmemiş kişide boştur.
    user_id: uuid.UUID | None
    display_name: str
    email: str | None
    has_phone: bool
    is_blocked: bool

    @property
    def sort_key(self) -> list[tuple[int, str]]:
        name = self.display_name.translate(_LOWER).lower()
        return [(_ALPHABET.find(letter), letter) for letter in name]
