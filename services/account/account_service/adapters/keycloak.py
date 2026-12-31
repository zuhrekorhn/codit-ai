"""Kullanıcının Keycloak'taki kaydı: kimlikler, kayıt formundaki onaylar, kapatma ve silme.

ports/identities.py arayüzünün gerçek hali.
"""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any, get_args
from urllib.parse import quote

import httpx2
from codit_platform.http_client import (
    ServiceClient,
    ServiceTokenError,
    ServiceTokenProvider,
    ServiceUnavailableError,
)

from account_service.domain.consent import ConsentDocument, ConsentType
from account_service.domain.profile import TokenClaims
from account_service.ports.identities import IdentityProviderUnavailableError

logger = logging.getLogger(__name__)

# Servis adından farklı, çünkü Keycloak her realm'de "account" adlı bir istemciyi kendisi açar.
CLIENT_ID = "account-service"
ADMIN_ROLE = "admin"
_REALM = "/admin/realms/codit"
_USERS = f"{_REALM}/users"

# Keycloak güncellemede bu alanları da ister, yoksa isteği reddeder. "enabled" bilerek yok:
# gönderilseydi yanlış paroladan geçici olarak kilitlenmiş hesabın kilidi açılırdı.
_KEPT_FIELDS = ("username", "email", "firstName", "lastName")


# Kayıt formundaki onay kutuları, ör. signup_terms (infra/keycloak/realm/codit-realm.json).
# Değeri, kullanıcıya gösterilen metnin sürümüdür.
_SIGNUP_PREFIX = "signup_"
# Formda zorunlu olduğu için formdan gelen herkeste doludur, başka yolla açılan hesapta yoktur.
_SIGNUP_MARK = f"{_SIGNUP_PREFIX}terms"
_PAGE = 100
# .invalid hiçbir zaman gerçek bir alan adı olmaz (RFC 2606).
_ERASED_DOMAIN = "silindi.invalid"


class KeycloakIdentityProvider:
    """keycloak, account-service istemcisinin token'ını taşıyan ServiceClient olmalıdır."""

    def __init__(self, keycloak: ServiceClient) -> None:
        self._keycloak = keycloak

    async def save_claims(self, subject: str, claims: TokenClaims) -> None:
        path = _user_path(subject)
        user = (await self._request("GET", path)).json()
        # Gönderilen özellikler eskilerin yerine geçer, bu yüzden diğerleri de korunur.
        attributes = user.get("attributes", {}) | {
            "uid": [str(claims.ids.user_id)],
            "wids": sorted(str(item) for item in claims.ids.workspace_ids),
            "consents": sorted(claims.consents),
        }
        await self._request("PUT", path, _kept(user) | {"attributes": attributes})

    async def approved_documents(self, subject: str) -> tuple[ConsentDocument, ...]:
        user = (await self._request("GET", _user_path(subject))).json()
        attributes = user.get("attributes", {})
        types: tuple[ConsentType, ...] = get_args(ConsentType)
        return tuple(
            ConsentDocument(consent_type, version)
            for consent_type in types
            for version in attributes.get(f"{_SIGNUP_PREFIX}{consent_type}", [])
            # İşaretlenmeyen kutu boş değer olarak gelir.
            if version
        )

    async def verified_email(self, subject: str) -> str | None:
        user = (await self._request("GET", _user_path(subject))).json()
        return user.get("email") if user.get("emailVerified") is True else None

    async def close(self, subject: str) -> None:
        path = _user_path(subject)
        try:
            found = await self._request("GET", path, missing_ok=True)
            if found.status_code == 404:
                return
            user = found.json()
            closed = {"enabled": False, "attributes": user.get("attributes", {})}
            # Önce giriş kapatılır. Yoksa kişi iki adımın arasında yeni bir oturum açabilirdi.
            await self._request("PUT", path, _kept(user) | closed, missing_ok=True)
            await self._request("POST", f"{path}/logout", missing_ok=True)
        except ServiceUnavailableError as error:
            raise IdentityProviderUnavailableError from error

    async def reopen(self, subject: str) -> None:
        path = _user_path(subject)
        try:
            found = await self._request("GET", path, missing_ok=True)
            if found.status_code == 404:
                return
            user = found.json()
            opened = {"enabled": True, "attributes": user.get("attributes", {})}
            # Kapatma yarıda kaldıysa eski oturumlar duruyor. Giriş açılınca geri gelmesinler.
            await self._request("POST", f"{path}/logout", missing_ok=True)
            await self._request("PUT", path, _kept(user) | opened, missing_ok=True)
        except ServiceUnavailableError as error:
            raise IdentityProviderUnavailableError from error

    async def reset_credentials(self, subject: str) -> None:
        try:
            await self._delete_credentials(subject, "password")
            # Açık oturumu olan biri, telefon silinince hemen kendi telefonunu tanıtabilirdi.
            await self._request("POST", f"{_user_path(subject)}/logout")
            await self._delete_credentials(subject, "otp")
        except ServiceUnavailableError as error:
            raise IdentityProviderUnavailableError from error

    async def has_phone(self, subject: str) -> bool:
        try:
            return bool(await self._credentials(subject, "otp"))
        except ServiceUnavailableError as error:
            raise IdentityProviderUnavailableError from error

    async def _credentials(self, subject: str, kind: str) -> list[str]:
        found = (await self._request("GET", f"{_user_path(subject)}/credentials")).json()
        return [credential["id"] for credential in found if credential["type"] == kind]

    async def _delete_credentials(self, subject: str, kind: str) -> None:
        for credential_id in await self._credentials(subject, kind):
            path = f"{_user_path(subject)}/credentials/{credential_id}"
            await self._request("DELETE", path, missing_ok=True)

    async def give_admin_role(self, subject: str) -> None:
        try:
            role = (await self._request("GET", f"{_REALM}/roles/{ADMIN_ROLE}")).json()
            await self._request("POST", f"{_user_path(subject)}/role-mappings/realm", [role])
        except ServiceUnavailableError as error:
            raise IdentityProviderUnavailableError from error

    async def end_sessions(self, subject: str) -> None:
        try:
            await self._request("POST", f"{_user_path(subject)}/logout", missing_ok=True)
        except ServiceUnavailableError as error:
            raise IdentityProviderUnavailableError from error

    async def remove_admin_role(self, subject: str) -> None:
        path = f"{_user_path(subject)}/role-mappings/realm"
        try:
            found = await self._request("GET", path, missing_ok=True)
            if found.status_code == 404:
                return
            # Keycloak rolü adıyla değil, kendi kaydındaki haliyle ister.
            admin = [role for role in found.json() if role["name"] == ADMIN_ROLE]
            if admin:
                await self._request("DELETE", path, admin, missing_ok=True)
        except ServiceUnavailableError as error:
            raise IdentityProviderUnavailableError from error

    async def erase(self, subject: str) -> None:
        path = _user_path(subject)
        try:
            user = await self._request("GET", path, missing_ok=True)
            if user.status_code != 404:
                await self._delete_user(subject, user.json())
        except ServiceUnavailableError as error:
            raise IdentityProviderUnavailableError from error

    async def unverified_signups(self, older_than: timedelta) -> list[str]:
        before = (datetime.now(UTC) - older_than).timestamp() * 1000
        found: list[str] = []
        first = 0
        while True:
            query = f"emailVerified=false&briefRepresentation=false&first={first}&max={_PAGE}"
            try:
                page = (await self._request("GET", f"{_USERS}?{query}")).json()
            except ServiceUnavailableError as error:
                raise IdentityProviderUnavailableError from error
            found += [user["id"] for user in page if _is_signup(user, before)]
            if len(page) < _PAGE:
                return found
            first += _PAGE

    async def erase_if_unverified(self, subject: str) -> bool:
        path = _user_path(subject)
        try:
            user = await self._request("GET", path, missing_ok=True)
            if user.status_code == 404 or user.json()["emailVerified"]:
                return False
            await self._delete_user(subject, user.json())
        except ServiceUnavailableError as error:
            raise IdentityProviderUnavailableError from error
        return True

    async def erase_rejected(self, subject: str, *, is_allowed: Callable[[str], bool]) -> bool:
        path = _user_path(subject)
        try:
            found = await self._request("GET", path, missing_ok=True)
            if found.status_code == 404:
                return False
            user = found.json()
            if not _has_signup_mark(user) or is_allowed(user.get("email") or ""):
                return False
            await self._delete_user(subject, user)
        except ServiceUnavailableError as error:
            raise IdentityProviderUnavailableError from error
        return True

    async def _delete_user(self, subject: str, user: dict[str, Any]) -> None:
        """Keycloak sildiği kişinin kullanıcı adını, yani e-postasını yönetici kaydına yazar.

        Kayıt 20 gün daha durduğu için e-posta silmeden önce değiştirilir.
        """
        path = _user_path(subject)
        email = f"{subject}@{_ERASED_DOMAIN}"
        erased = {"username": email, "email": email, "attributes": user.get("attributes") or {}}
        await self._request("PUT", path, erased, missing_ok=True)
        await self._request("DELETE", path, missing_ok=True)

    async def _request(
        self,
        method: str,
        path: str,
        body: dict[str, object] | list[dict[str, object]] | None = None,
        *,
        missing_ok: bool = False,
    ) -> httpx2.Response:
        try:
            response = await self._keycloak.request(method, path, json=body)
        except ServiceTokenError as error:
            logger.error("keycloak.token_refused")
            raise ServiceUnavailableError(self._keycloak.service) from error
        if response.is_success or (missing_ok and response.status_code == 404):
            return response
        # Yetki ya da ayar hatası. Çağıran sonra yeniden deneyebilsin diye geçici sayılır.
        logger.error(
            "keycloak.user_not_updated", extra={"method": method, "status": response.status_code}
        )
        raise ServiceUnavailableError(self._keycloak.service)


def _user_path(subject: str) -> str:
    return f"{_USERS}/{quote(subject, safe='')}"


def _is_signup(user: dict[str, Any], before: float) -> bool:
    return _has_signup_mark(user) and user["createdTimestamp"] < before


def _has_signup_mark(user: dict[str, Any]) -> bool:
    return bool((user.get("attributes") or {}).get(_SIGNUP_MARK))


def _kept(user: dict[str, Any]) -> dict[str, object]:
    return {name: user[name] for name in _KEPT_FIELDS if name in user}


@asynccontextmanager
async def open_identity_provider(
    keycloak_url: str, client_secret: str, transport: httpx2.AsyncBaseTransport | None = None
) -> AsyncIterator[KeycloakIdentityProvider]:
    """Keycloak'a account-service istemcisiyle bağlanır. transport yalnızca testler içindir."""
    async with ServiceClient("keycloak", keycloak_url, transport=transport) as keycloak:
        token = ServiceTokenProvider(keycloak, client_id=CLIENT_ID, client_secret=client_secret)
        async with ServiceClient(
            "keycloak", keycloak_url, auth=token, transport=transport
        ) as admin:
            yield KeycloakIdentityProvider(admin)
