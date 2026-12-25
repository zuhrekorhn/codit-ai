"""Sağlayıcı anahtarlarının LiteLLM'deki kaydı (ports/provider_keys.py, ADR 0010).

LiteLLM anahtarı kendi veritabanında şifreli tutar. Kaydın adı yuvanın adıdır (openai, openai-2),
modeller ona infra/litellm/config.yaml'da litellm_credential_name ile bağlanır. Bu uçlara yalnızca
bu adapter'ın kendi anahtarı ulaşabilir (infra/litellm/keys.py).
"""

import logging
from collections.abc import Mapping
from datetime import datetime
from typing import Any

import httpx2
from codit_platform.http_client import ServiceClient, ServiceUnavailableError

from model_service.adapters.litellm import MasterKey
from model_service.domain.provider_key import KEY_PROVIDERS, KEY_SLOTS, KeySlot, ProviderKey

logger = logging.getLogger(__name__)

_PATH = "/credentials"
_SAVED_AT = "saved_at"


def credential_name(slot: KeySlot) -> str:
    """İlk yuvanın eki yoktur, çok anahtardan önce girilen anahtar orada durur."""
    return slot.provider if slot.number == 1 else f"{slot.provider}-{slot.number}"


_SLOTS = {
    credential_name(slot): slot
    for slot in (KeySlot(provider, number) for provider in KEY_PROVIDERS for number in KEY_SLOTS)
}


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

    async def saved(self) -> Mapping[KeySlot, datetime | None]:
        response = await self._client.get(_PATH)
        self._expect(response, 200)
        # Cevapta anahtarın birkaç karakteri de vardır, onlar okunmaz.
        saved = {
            item["credential_name"]: item.get("credential_info") or {}
            for item in response.json()["credentials"]
        }
        return {slot: _time(saved[name]) for name, slot in _SLOTS.items() if name in saved}

    async def add(self, slot: KeySlot, key: ProviderKey, at: datetime) -> bool:
        # LiteLLM var olan kaydın üstüne POST ile yazmaz. İki admin aynı anda eklerse biri 409 alır.
        response = await self._write("POST", _PATH, _body(slot, key, at))
        self._expect(response, 200, 409)
        return response.status_code == 200

    async def save(self, slot: KeySlot, key: ProviderKey, at: datetime) -> None:
        path, body = f"{_PATH}/{credential_name(slot)}", _body(slot, key, at)
        response = await self._write("PATCH", path, body)
        if response.status_code == 404:
            response = await self._write("POST", _PATH, body)
        if response.status_code == 409:
            # İki istek arasında başka bir admin aynı sağlayıcıyı bağladı.
            response = await self._write("PATCH", path, body)
        self._expect(response, 200)

    async def remove(self, slot: KeySlot) -> None:
        path = f"{_PATH}/{credential_name(slot)}"
        self._expect(await self._write("DELETE", path), 200, 404)

    async def _write(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> httpx2.Response:
        return await self._client.request(method, path, json=body, retry=False)

    def _expect(self, response: httpx2.Response, *statuses: int) -> None:
        if response.status_code not in statuses:
            # Gövde yazılmaz, LiteLLM hata metnine gönderilen değeri koyabilir.
            logger.error("litellm.credential_refused", extra={"status": response.status_code})
            raise ServiceUnavailableError(self._client.service)


def _body(slot: KeySlot, key: ProviderKey, at: datetime) -> dict[str, Any]:
    return {
        "credential_name": credential_name(slot),
        "credential_values": {"api_key": key.value},
        "credential_info": {_SAVED_AT: at.isoformat()},
    }


def _time(info: Mapping[str, Any]) -> datetime | None:
    value = info.get(_SAVED_AT)
    return datetime.fromisoformat(value) if isinstance(value, str) else None
