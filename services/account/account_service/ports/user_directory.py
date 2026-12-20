"""Üyelerin e-postası. Gerçek hali adapters/user_directory.py'de (Keycloak)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol


class DirectoryUnavailableError(Exception):
    """E-postalar şu an okunamıyor."""


@dataclass(frozen=True)
class DirectoryMatches:
    # Bulunan kişilerin Keycloak kimliği (sub) ve e-postası.
    emails: Mapping[str, str | None]
    # Eşleşen kişi çok olduğu için yalnızca bir kısmı geldi.
    is_partial: bool = False


class UserDirectory(Protocol):
    async def find(self, words: Sequence[str]) -> DirectoryMatches:
        """E-postasında ya da adında bütün kelimeler geçen kişileri bulur."""
        ...

    async def emails(self, subjects: Sequence[str]) -> Mapping[str, str | None]:
        """Verilen kişilerin e-postaları. Keycloak'ta olmayan kişi cevapta da yoktur."""
        ...
