"""Her anahtarın açtığı modeller, LiteLLM'in model listesinden (ports/provider_keys.py).

LiteLLM modeli yuvanın önekiyle listeler: openai/gpt-7 ilk, openai-2/gpt-7 ikinci anahtarındır.
"""

import logging
from collections.abc import Mapping

import httpx2
from codit_platform.http_client import ServiceClient, ServiceUnavailableError

from model_service.adapters.litellm import MasterKey
from model_service.domain.provider_key import KEY_PROVIDERS, KEY_SLOTS, KeySlot

logger = logging.getLogger(__name__)

# Model adındaki önek yalnızca Google'da sağlayıcının adından farklı (infra/litellm/config.yaml).
_PREFIXES = {
    f"{'gemini' if provider == 'google' else provider}{'' if number == 1 else f'-{number}'}": (
        KeySlot(provider, number)
    )
    for provider in KEY_PROVIDERS
    for number in KEY_SLOTS
}


class LiteLLMKeyModels:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = ServiceClient(
            "litellm/key-models", base_url, auth=MasterKey(api_key), transport=transport
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def opened(self) -> Mapping[KeySlot, frozenset[str]]:
        response = await self._client.get("/v1/models")
        if response.status_code != 200:
            logger.error("litellm.key_models_refused", extra={"status": response.status_code})
            raise ServiceUnavailableError(self._client.service)
        found: dict[KeySlot, set[str]] = {}
        for item in response.json()["data"]:
            prefix, _, name = item["id"].partition("/")
            # LiteLLM sorulamayan anahtar için yıldızlı adı olduğu gibi bırakabilir.
            if prefix in _PREFIXES and name not in ("", "*"):
                found.setdefault(_PREFIXES[prefix], set()).add(name)
        return {slot: frozenset(names) for slot, names in found.items()}
