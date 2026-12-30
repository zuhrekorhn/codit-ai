"""Yöneticinin bir üyeyi engellemesi."""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class BlockReason(StrEnum):
    """Denetim kaydına yazılır, üyeye gösterilmez."""

    ABUSE = "abuse"
    SECURITY = "security"
    OTHER = "other"


@dataclass(frozen=True)
class Actor:
    """İşlemi yapan yönetici."""

    user_id: uuid.UUID
    roles: Collection[str]


@dataclass(frozen=True)
class BlockState:
    # Boşsa üye engelli değildir.
    blocked_at: datetime | None
    # Giriş sistemi bu duruma getirildi mi?
    is_applied: bool


class SelfBlockError(Exception):
    """Yönetici kendi engelini değiştiremez, yoksa paneli açacak kimse kalmayabilir."""


class ActorBlockedError(Exception):
    """İşlemi yapan yönetici engelli. Elindeki token bitene kadar istek atabilir."""


class ActorNotAdminError(Exception):
    """İşlemi yapanın yetkisi kaldırılmış. Elindeki token bitene kadar istek atabilir."""


class UserIsAdminError(Exception):
    """Yönetici engellenemez, önce yetkisi kaldırılır."""


class AccountDeletedError(Exception):
    """Silinen hesap engellenemez, engeli de kaldırılamaz."""
