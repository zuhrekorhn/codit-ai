"""Misafirin mesajına konan, yöneticinin değiştirebildiği sınır."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class GuestSettings:
    # Tek bir mesajda yazılabilecek en fazla karakter.
    max_characters: int


@dataclass(frozen=True)
class SettingsEditor:
    """Ayarı değiştiren yönetici. Denetim kaydına yazılır."""

    user_id: uuid.UUID
    roles: frozenset[str]
