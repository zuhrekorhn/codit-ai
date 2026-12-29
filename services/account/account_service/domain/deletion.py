"""Hesap silme kuralları (services/account/SCHEMA.md, Hesap silme)."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

# Silme geri alınamaz. Açık kalmış bir bilgisayarda başkası hesabı silemesin diye kullanıcı
# parolasını bu süre içinde girmiş olmalıdır.
SIGN_IN_VALID_FOR = timedelta(minutes=5)
# Silinen hesabın Keycloak'taki kaydı bu süre sonunda silinir. Yasal sınır 30 gün, aradaki
# 5 gün hata olursa yeniden denemek için. Süre danışman teyidi bekliyor (docs/DATA_RETENTION.md).
IDENTITY_KEPT_FOR = timedelta(days=25)
# E-postası bu sürede doğrulanmayan üyelik denemesi silinir. Doğrulama bağlantısı 1 gün geçerli,
# kalan günler yarıda bırakıp geri dönenler için.
UNVERIFIED_SIGNUP_KEPT_FOR = timedelta(days=7)
# Üyeliğe kabul edilmeyen kişinin Keycloak kaydı son denemesinden bu kadar sonra silinir.
REJECTED_SIGNUP_KEPT_FOR = timedelta(days=7)
# Kimliği silinen hesabın adının yerine yazılır.
ERASED_DISPLAY_NAME = "Silinmiş kullanıcı"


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


def erased_subject(user_id: uuid.UUID) -> str:
    """Keycloak kimliğinin yerine yazılan, kişiyi göstermeyen değer. Her hesapta farklıdır."""
    return f"deleted:{user_id}"
