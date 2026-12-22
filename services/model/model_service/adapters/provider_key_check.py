"""Anahtarı sağlayıcının kendi sunucusunda dener (ports/provider_keys.py).

Dört sağlayıcının da model listesi ucu ücretsizdir. LiteLLM'in deneme ucu modele gerçek bir istek
gönderdiği için kullanılmaz. Adresler sabittir ve yönlendirme izlenmez, anahtar başka bir sunucuya
gidemez. Sağlayıcının cevabı log'a yazılmaz: OpenAI ve DeepSeek hata metnine anahtarın bir
kısmını koyuyor.
"""

import logging
from dataclasses import dataclass

import httpx2

from model_service.domain.provider_key import (
    KeyProvider,
    ProviderKey,
    ProviderKeyRejectedError,
    ProviderUnreachableError,
)

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class _Endpoint:
    url: str
    header: str
    prefix: str = ""
    extra: tuple[tuple[str, str], ...] = ()
    rejected: frozenset[int] = frozenset({401, 403})


_ENDPOINTS: dict[KeyProvider, _Endpoint] = {
    "openai": _Endpoint("https://api.openai.com/v1/models", "Authorization", "Bearer "),
    "anthropic": _Endpoint(
        "https://api.anthropic.com/v1/models?limit=1",
        "x-api-key",
        extra=(("anthropic-version", "2023-06-01"),),
    ),
    "google": _Endpoint(
        # Google anahtarı adreste de kabul eder. Adres log'lara girebildiği için başlıkta gider.
        "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
        "x-goog-api-key",
        # Google geçersiz anahtara 400 döner. İstek hep aynı olduğu için 400'ün başka nedeni yok.
        rejected=frozenset({400, 401, 403}),
    ),
    "deepseek": _Endpoint("https://api.deepseek.com/models", "Authorization", "Bearer "),
}


class HttpProviderKeyCheck:
    def __init__(self, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        # trust_env=False: ortamdaki bir proxy ayarı anahtarı başka bir yerden geçiremez.
        self._http = httpx2.AsyncClient(
            timeout=TIMEOUT_SECONDS, follow_redirects=False, trust_env=False, transport=transport
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __call__(self, provider: KeyProvider, key: ProviderKey) -> None:
        endpoint = _ENDPOINTS[provider]
        headers = {endpoint.header: endpoint.prefix + key.value, **dict(endpoint.extra)}
        try:
            response = await self._http.get(endpoint.url, headers=headers)
        except httpx2.TransportError as error:
            logger.warning(
                "provider_key.check_failed",
                extra={"provider": provider, "error": type(error).__name__},
            )
            raise ProviderUnreachableError from None
        if response.status_code == 200:
            return
        logger.warning(
            "provider_key.not_accepted",
            extra={"provider": provider, "status": response.status_code},
        )
        if response.status_code in endpoint.rejected:
            raise ProviderKeyRejectedError
        raise ProviderUnreachableError
