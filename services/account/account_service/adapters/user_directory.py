"""Üyelerin e-postası ve panelin yöneticileri Keycloak'tan okunur.

ports/user_directory.py ve ports/admin_directory.py arayüzlerinin gerçek hali.

E-posta hiçbir yere kopyalanmaz ve log'a yazılmaz.

Bağlantıları girişin kullandığından ayrıdır. Ortak olsaydı panelin başarısız istekleri devre
kesiciyi açar, o sırada üye de olunamazdı.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlencode

import httpx2
from codit_platform.http_client import (
    ServiceClient,
    ServiceTokenError,
    ServiceTokenProvider,
    ServiceUnavailableError,
)

from account_service.adapters.keycloak import CLIENT_ID
from account_service.ports.admin_directory import DirectoryAdmin, DirectoryMember
from account_service.ports.user_directory import DirectoryMatches, DirectoryUnavailableError

logger = logging.getLogger(__name__)

MAX_MATCHES = 100
# Sınır verilmezse Keycloak ilk 100 yöneticiyi döner, gerisini söylemez.
MAX_ADMINS = 1000
# Panel cevabı 5 saniye bekler. Keycloak asılı kalırsa liste e-postasız da olsa yetişmeli.
TIMEOUT_SECONDS = 2.5
# Tek isteğin sınırı toplamdan kısadır. Yoksa istek hep yarıda kesilir, devre hiç açılmazdı.
CONNECT_TIMEOUT_SECONDS = 0.5
READ_TIMEOUT_SECONDS = 1.0
TOKEN_READ_TIMEOUT_SECONDS = 0.5


class KeycloakUserDirectory:
    def __init__(
        self,
        keycloak_url: str,
        client_secret: str,
        transport: httpx2.AsyncBaseTransport | None = None,
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        self._token_client = ServiceClient(
            "keycloak",
            keycloak_url,
            connect_timeout=CONNECT_TIMEOUT_SECONDS,
            read_timeout=TOKEN_READ_TIMEOUT_SECONDS,
            transport=transport,
        )
        token = ServiceTokenProvider(
            self._token_client, client_id=CLIENT_ID, client_secret=client_secret
        )
        self._client = ServiceClient(
            "keycloak",
            keycloak_url,
            connect_timeout=CONNECT_TIMEOUT_SECONDS,
            read_timeout=READ_TIMEOUT_SECONDS,
            auth=token,
            transport=transport,
        )
        self._timeout = timeout

    async def aclose(self) -> None:
        await self._client.aclose()
        await self._token_client.aclose()

    async def find(self, words: Sequence[str]) -> DirectoryMatches:
        # Yıldız olmadan Keycloak yalnızca baştan eşleşene bakar.
        search = " ".join(f"*{word}*" for word in words)
        emails = await self._search(search, MAX_MATCHES)
        return DirectoryMatches(emails, is_partial=len(emails) >= MAX_MATCHES)

    async def emails(self, subjects: Sequence[str]) -> Mapping[str, str | None]:
        if not subjects:
            return {}
        return await self._search("id:" + " ".join(subjects), len(subjects))

    async def _search(self, search: str, limit: int) -> dict[str, str | None]:
        query = urlencode({"search": search, "max": limit, "briefRepresentation": "true"})
        async with self._in_time():
            found = await self._read(f"/users?{query}")
        return {user["id"]: user.get("email") for user in found}

    async def admins(self) -> Sequence[DirectoryAdmin]:
        async with self._in_time():
            found = await self._role_holders()
            return await asyncio.gather(*(self._admin(user) for user in found))

    async def admin_subjects(self) -> Mapping[str, bool]:
        async with self._in_time():
            return {user["id"]: user["enabled"] for user in await self._role_holders()}

    async def _role_holders(self) -> list[dict[str, Any]]:
        return await self._read(f"/roles/admin/users?max={MAX_ADMINS}")

    async def member(self, email: str) -> DirectoryMember | None:
        # Keycloak e-postaları küçük harfle saklar.
        wanted = email.strip().lower()
        async with self._in_time():
            found = await self._read(f"/users?{urlencode({'email': wanted, 'exact': 'true'})}")
            user = next((user for user in found if user.get("email") == wanted), None)
            if user is None:
                return None
            return DirectoryMember(
                subject=user["id"],
                email=wanted,
                has_phone=await self._has_phone(user["id"]),
                is_enabled=user["enabled"],
                is_email_verified=user["emailVerified"],
            )

    async def _has_phone(self, subject: str) -> bool:
        credentials = await self._read(f"/users/{subject}/credentials")
        return any(credential["type"] == "otp" for credential in credentials)

    async def _admin(self, user: dict[str, Any]) -> DirectoryAdmin:
        return DirectoryAdmin(
            subject=user["id"],
            name=f"{user.get('firstName') or ''} {user.get('lastName') or ''}".strip(),
            email=user.get("email"),
            has_phone=await self._has_phone(user["id"]),
            is_enabled=user["enabled"],
        )

    @asynccontextmanager
    async def _in_time(self) -> AsyncIterator[None]:
        """İçindeki bütün istekler birlikte bu süreyi aşamaz."""
        try:
            async with asyncio.timeout(self._timeout):
                yield
        except (TimeoutError, ServiceTokenError, ServiceUnavailableError) as error:
            logger.warning("keycloak.directory_unavailable", extra={"error": type(error).__name__})
            raise DirectoryUnavailableError from error

    async def _read(self, path: str) -> list[dict[str, Any]]:
        response = await self._client.get(f"/admin/realms/codit{path}", retry=False)
        if response.status_code != 200:
            logger.error("keycloak.directory_refused", extra={"status": response.status_code})
            raise DirectoryUnavailableError
        found: list[dict[str, Any]] = response.json()
        return found
