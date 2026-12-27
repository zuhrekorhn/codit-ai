"""Yöneticinin panelde gördüğü üye."""

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class ListedUser:
    user_id: uuid.UUID
    # Keycloak'taki kimliği. E-postası onunla okunur.
    subject: str
    display_name: str
    personal_workspace_id: uuid.UUID
    created_at: datetime
    # Doluysa kişi hesabını silmiştir.
    deleted_at: datetime | None
    # Doluysa yönetici engellemiştir.
    blocked_at: datetime | None
    # Engel ya da kaldırılması giriş sistemine henüz işlenmedi.
    is_block_pending: bool


@dataclass(frozen=True)
class UserPosition:
    """Listede kalınan yer. Aynı anda üye olanları kimlikleri ayırır."""

    created_at: datetime
    user_id: uuid.UUID


@dataclass(frozen=True)
class UserPage:
    users: tuple[ListedUser, ...]
    # Boşsa liste bitmiştir.
    next: UserPosition | None


class UserNotFoundError(Exception):
    """Bu kimlikte bir üye yok."""
