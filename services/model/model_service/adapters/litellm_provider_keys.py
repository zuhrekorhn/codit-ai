"""Sağlayıcı anahtarlarının LiteLLM'deki kaydı (ports/provider_keys.py, ADR 0010).

LiteLLM anahtarı kendi veritabanında şifreli tutar. Kaydın adı sağlayıcının adıdır, modeller ona
infra/litellm/config.yaml'da litellm_credential_name ile bağlanır. Bu uçlara yalnızca bu adapter'ın
kendi anahtarı ulaşabilir (infra/litellm/keys.py).
"""

import logging
from collections.abc import Mapping
from datetime import datetime
from typing import Any

import httpx2
from codit_platform.http_client import ServiceClient, ServiceUnavailableError

from model_service.adapters.litellm import MasterKey
from model_service.domain.provider_key import KEY_PROVIDERS, KeyProvider, ProviderKey

logger = logging.getLogger(__name__)

_PATH = "/credentials"
_SAVED_AT = "saved_at"


class LiteLLMProviderKeys:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = ServiceClient(
            "litellm/credentials", base_url, auth=MasterKey(api_key), transport=transport
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def connected(self) -> Mapping[KeyProvider, datetime | None]:
        response = await self._client.get(_PATH)
        self._expect(response, 200)
        # Cevapta anahtarın birkaç karakteri de vardır, onlar okunmaz.
        saved = {
            item["credential_name"]: item.get("credential_info") or {}
            for item in response.json()["credentials"]
        }
        return {name: _time(saved[name]) for name in KEY_PROVIDERS if name in saved}

    async def save(self, provider: KeyProvider, key: ProviderKey, at: datetime) -> None:
        body = {
            "credential_name": provider,
            "credential_values": {"api_key": key.value},
            "credential_info": {_SAVED_AT: at.isoformat()},
        }
        response = await self._write("PATCH", f"{_PATH}/{provider}", body)
        if response.status_code == 404:
            response = await self._write("POST", _PATH, body)
        if response.status_code == 409:
            # İki istek arasında başka bir admin aynı sağlayıcıyı bağladı.
            response = await self._write("PATCH", f"{_PATH}/{provider}", body)
        self._expect(response, 200)

    async def remove(self, provider: KeyProvider) -> None:
        self._expect(await self._write("DELETE", f"{_PATH}/{provider}"), 200, 404)

    async def _write(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> httpx2.Response:
        return await self._client.request(method, path, json=body, retry=False)

    def _expect(self, response: httpx2.Response, *statuses: int) -> None:
        if response.status_code not in statuses:
            # Gövde yazılmaz, LiteLLM hata metnine gönderilen değeri koyabilir.
            logger.error("litellm.credential_refused", extra={"status": response.status_code})
            raise ServiceUnavailableError(self._client.service)


def _time(info: Mapping[str, Any]) -> datetime | None:
    value = info.get(_SAVED_AT)
    return datetime.fromisoformat(value) if isinstance(value, str) else None
