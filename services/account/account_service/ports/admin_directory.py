"""Panelin yöneticileri. Gerçek hali adapters/user_directory.py'de (Keycloak)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class DirectoryAdmin:
    # Keycloak kimliği (sub).
    subject: str
    # Keycloak'taki adı. Yazılmamışsa boştur.
    name: str
    email: str | None
    has_phone: bool
    is_enabled: bool


@dataclass(frozen=True)
class DirectoryMember:
    subject: str
    email: str
    has_phone: bool
    is_enabled: bool
    is_email_verified: bool


class MemberLookup(Protocol):
    async def member(self, email: str) -> DirectoryMember | None:
        """E-postası tam eşleşen kişi. Büyük küçük harf fark etmez.

        Okunamazsa DirectoryUnavailableError verir.
        """
        ...


class AdminRoles(Protocol):
    async def admin_subjects(self) -> Mapping[str, bool]:
        """Admin rolü olanların Keycloak kimliği ve hesabının orada açık olup olmadığı.

        Okunamazsa DirectoryUnavailableError verir.
        """
        ...


class AdminDirectory(Protocol):
    async def admins(self) -> Sequence[DirectoryAdmin]:
        """Admin rolü olan herkes. Biri bile okunamazsa DirectoryUnavailableError verir.

        Eksik bir liste dönmez, çünkü panele kimin girebildiğine bu listeden bakılır.
        """
        ...
