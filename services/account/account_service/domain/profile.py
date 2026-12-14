"""Profil, çalışma alanı ve profil açma kuralı (services/account/SCHEMA.md, İlk giriş)."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

WorkspaceKind = Literal["personal", "team"]
WorkspaceRole = Literal["owner", "member"]

# Sözleşmedeki sınırla aynı (account.yaml, PATCH /v1/me).
DISPLAY_NAME_MAX_LENGTH = 100
# Keycloak kayıtta adı zorunlu tutar. Yine de ad gelmezse giriş engellenmez.
DEFAULT_DISPLAY_NAME = "Kullanıcı"
# Alanın adına kullanıcının adını yazmıyorum: kullanıcı adını değiştirince eski ad kalırdı.
PERSONAL_WORKSPACE_NAME = "Kişisel alan"


@dataclass(frozen=True)
class Membership:
    """Kullanıcının üye olduğu bir çalışma alanı ve oradaki rolü."""

    workspace_id: uuid.UUID
    name: str
    kind: WorkspaceKind
    role: WorkspaceRole


@dataclass(frozen=True)
class AssignedIds:
    """Diğer servislerin kullanıcıyı tanıdığı kimlikler. Token'da uid ve wids olarak taşınır."""

    user_id: uuid.UUID
    workspace_ids: frozenset[uuid.UUID]


@dataclass(frozen=True)
class TokenClaims:
    """account'un Keycloak'a yazdığı, Keycloak'ın da token'a eklediği bilgiler."""

    ids: AssignedIds
    # Verilmiş zorunlu onaylar, metnin sürümüyle, ör. terms:v1 (ADR 0013).
    consents: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Profile:
    user_id: uuid.UUID
    display_name: str
    created_at: datetime
    memberships: tuple[Membership, ...]
    deleted_at: datetime | None = None

    @property
    def ids(self) -> AssignedIds:
        return AssignedIds(self.user_id, frozenset(m.workspace_id for m in self.memberships))


@dataclass(frozen=True)
class NewProfile:
    """İlk girişte açılacak kayıtlar: kullanıcı ve sahibi olduğu kişisel alan."""

    subject: str
    user_id: uuid.UUID
    display_name: str
    workspace: Membership


@dataclass(frozen=True)
class UserRegistered:
    """Diğer servislere haber verilir: yeni bir kullanıcının profili açıldı."""

    user_id: uuid.UUID
    workspace_id: uuid.UUID
    trial_session_id: uuid.UUID | None = None


class AccountDeletedError(Exception):
    """Kullanıcı hesabını silmiş. Hesap yeniden açılmaz."""


def new_profile(subject: str, name: str | None) -> NewProfile:
    """Keycloak'ta kayıtlı kişi için profil ve kişisel çalışma alanı hazırlar."""
    display_name = " ".join((name or "").split())[:DISPLAY_NAME_MAX_LENGTH].rstrip()
    return NewProfile(
        subject=subject,
        user_id=uuid.uuid4(),
        display_name=display_name or DEFAULT_DISPLAY_NAME,
        workspace=Membership(uuid.uuid4(), PERSONAL_WORKSPACE_NAME, "personal", "owner"),
    )
