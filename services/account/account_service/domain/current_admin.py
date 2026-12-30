"""Şu an yönetici olanlar. Son yöneticiyi koruyan kurallar buna bakar."""

import uuid
from collections.abc import Collection
from dataclasses import dataclass


@dataclass(frozen=True)
class CurrentAdmin:
    # Keycloak kimliği (sub).
    subject: str
    # Siteye hiç girmemiş kişide boştur.
    user_id: uuid.UUID | None
    # Engelli ya da Keycloak'ta kapatılmış yönetici panele giremez.
    can_sign_in: bool


class LastAdminError(Exception):
    """Bu kişi giderse panele girebilecek kimse kalmaz."""


def is_last_admin(admins: Collection[CurrentAdmin], subject: str) -> bool:
    """Kişi yöneticiyse ve ondan başka panele girebilen yoksa True döner."""
    if all(admin.subject != subject for admin in admins):
        return False
    return not any(admin.can_sign_in for admin in admins if admin.subject != subject)
