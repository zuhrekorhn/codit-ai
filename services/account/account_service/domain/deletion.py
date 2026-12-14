"""Hesap silme kuralları (services/account/SCHEMA.md, Hesap silme)."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

# Silme geri alınamaz. Açık kalmış bir bilgisayarda başkası hesabı silemesin diye kullanıcı
# parolasını bu süre içinde girmiş olmalıdır.
SIGN_IN_VALID_FOR = timedelta(minutes=5)


class ReauthenticationRequiredError(Exception):
    """Kullanıcı parolasını yakın zamanda girmemiş, yeniden giriş yapmalı."""


@dataclass(frozen=True)
class DeletedAccount:
    """Silinmiş hesap ve sahibinin Keycloak'taki kimliği."""

    user_id: uuid.UUID
    subject: str


def signed_in_recently(authenticated_at: datetime | None, now: datetime) -> bool:
    """Girişin ne zaman yapıldığı bilinmiyorsa yakın sayılmaz."""
    return authenticated_at is not None and now - authenticated_at <= SIGN_IN_VALID_FOR
