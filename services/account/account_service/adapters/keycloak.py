"""uid, wids ve consents'in Keycloak'a yazılması (ports/identities.py arayüzünün gerçek hali)."""

import logging
from urllib.parse import quote

import httpx2
from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError

from account_service.domain.profile import TokenClaims

logger = logging.getLogger(__name__)

# Keycloak güncellemede bu alanları da ister, yoksa isteği reddeder. "enabled" bilerek yok:
# gönderilseydi yanlış paroladan geçici olarak kilitlenmiş hesabın kilidi açılırdı.
_KEPT_FIELDS = ("username", "email", "firstName", "lastName")


class KeycloakIdentityProvider:
    """keycloak, account-service istemcisinin token'ını taşıyan ServiceClient olmalıdır."""

    def __init__(self, keycloak: ServiceClient) -> None:
        self._keycloak = keycloak

    async def save_claims(self, subject: str, claims: TokenClaims) -> None:
        path = f"/admin/realms/codit/users/{quote(subject, safe='')}"
        user = (await self._request("GET", path)).json()
        # Gönderilen özellikler eskilerin yerine geçer, bu yüzden diğerleri de korunur.
        attributes = user.get("attributes", {}) | {
            "uid": [str(claims.ids.user_id)],
            "wids": sorted(str(item) for item in claims.ids.workspace_ids),
            "consents": sorted(claims.consents),
        }
        body = {name: user[name] for name in _KEPT_FIELDS if name in user}
        await self._request("PUT", path, body | {"attributes": attributes})

    async def _request(
        self, method: str, path: str, body: dict[str, object] | None = None
    ) -> httpx2.Response:
        try:
            response = await self._keycloak.request(method, path, json=body)
        except ServiceTokenError as error:
            logger.error("keycloak.token_refused")
            raise ServiceUnavailableError(self._keycloak.service) from error
        if response.is_success:
            return response
        # Yetki ya da ayar hatası. Kullanıcı tekrar deneyebilsin diye uç 503 döner.
        logger.error(
            "keycloak.user_not_updated", extra={"method": method, "status": response.status_code}
        )
        raise ServiceUnavailableError(self._keycloak.service)
