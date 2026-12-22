"""İkinci fiyat kaynağı: OpenRouter'ın herkese açık listesi (ports/second_prices.py).

Aynı modeli birçok barındırıcı farklı fiyatla sunar. Yalnızca sağlayıcının kendi satırı okunur.
Anahtar gönderilmez, adres sabittir ve yönlendirme izlenmez. İz başlığı (traceparent) da
gitmesin diye ServiceClient değil, düz istemci kullanılır.
"""

import asyncio
import json
import logging
import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

import httpx2

from model_service.adapters.dollars import MICRO_CENTS, PER_MTOK, whole
from model_service.domain.known_model import KnownKind, PriceSourceUnreachableError
from model_service.domain.managed_model import SEARCH_PROVIDERS, PriceAmounts, Provider

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 10.0
# Bir modelin cevabı 10 KB kadar. Sınır, bozuk bir cevabın belleği doldurmasını önler.
MAX_BYTES = 1_000_000

_URL = "https://openrouter.ai/api/v1/models/{author}/{name}/endpoints"
# Katalogdaki adın öneki: sağlayıcı, OpenRouter'daki adı ve kendi satırının etiketi. Etiketin
# devamı varsa (ör. openai/flex) satır başka bir tarifedir.
_SOURCES: dict[str, tuple[Provider, str, str]] = {
    "openai": ("openai", "openai", "openai"),
    "anthropic": ("anthropic", "anthropic", "anthropic"),
    "gemini": ("google", "google", "google-ai-studio"),
    "deepseek": ("deepseek", "deepseek", "deepseek"),
}
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_LONG_FIELDS = {
    "prompt": "long_input_per_mtok",
    "completion": "long_output_per_mtok",
    "input_cache_read": "long_cache_read_per_mtok",
    "input_cache_write": "long_cache_write_per_mtok",
}


class OpenRouterPrices:
    def __init__(self, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._http = httpx2.AsyncClient(
            timeout=TIMEOUT_SECONDS, follow_redirects=False, trust_env=False, transport=transport
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __call__(self, gateway_model_name: str, kind: KnownKind) -> PriceAmounts | None:
        prefix, _, name = gateway_model_name.partition("/")
        if prefix not in _SOURCES or not _NAME.fullmatch(name):
            return None
        provider, author, tag = _SOURCES[prefix]
        body = await self._get(_URL.format(author=author, name=name))
        if body is None:
            return None
        try:
            row = _official_row(json.loads(body, parse_float=Decimal)["data"], name, tag)
            return None if row is None else _price(row["pricing"], kind, provider)
        except (ValueError, ArithmeticError, LookupError, TypeError, AttributeError) as error:
            # Okunamayan fiyat doğrulanmış sayılmaz. Biçim değiştiyse bu satırdan anlaşılır.
            logger.warning(
                "second_price.unreadable",
                extra={"model": gateway_model_name, "error": type(error).__name__},
            )
            return None

    async def _get(self, url: str) -> bytes | None:
        """Cevabın gövdesi. Model orada yoksa None."""
        body = bytearray()
        try:
            async with (
                asyncio.timeout(TIMEOUT_SECONDS),
                self._http.stream("GET", url) as response,
            ):
                if response.status_code == 404:
                    return None
                if response.status_code != 200:
                    raise _unreachable(f"status_{response.status_code}")
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise _unreachable("too_large")
        except (httpx2.HTTPError, TimeoutError) as error:
            raise _unreachable(type(error).__name__) from None
        return bytes(body)


def _unreachable(reason: str) -> PriceSourceUnreachableError:
    logger.warning("second_price.unreachable", extra={"reason": reason})
    return PriceSourceUnreachableError()


def _official_row(data: Mapping[str, Any], name: str, tag: str) -> Mapping[str, Any] | None:
    """Sağlayıcının kendi satırı. Ad başka bir modele yönlendirildiyse satır yok sayılır."""
    found = data["id"].partition("/")[2]
    # Claude sürümleri bizde tireyle (4-6), orada noktayla (4.6) yazılır.
    if found.replace(".", "-") != name.replace(".", "-"):
        return None
    return next((row for row in data["endpoints"] if row["tag"] == tag), None)


def _price(pricing: Mapping[str, Any], kind: KnownKind, provider: Provider) -> PriceAmounts:
    if _amount(pricing, "request", MICRO_CENTS):
        raise ValueError("istek başına ücreti tutan bir alanımız yok")
    if kind == "image":
        return PriceAmounts(
            _required(pricing, "prompt"), _required(pricing, "image_output"), None, None, None, None
        )
    # Google önbelleğe yazmayı token başına değil, saklanan saat başına ücretlendirir.
    has_write_price = provider != "google"
    return PriceAmounts(
        input_per_mtok=_required(pricing, "prompt"),
        output_per_mtok=_required(pricing, "completion"),
        cache_read_per_mtok=_amount(pricing, "input_cache_read", PER_MTOK),
        cache_write_per_mtok=_amount(pricing, "input_cache_write", PER_MTOK)
        if has_write_price
        else None,
        unit=None,
        unit_price=None,
        **_long_prices(pricing, has_write_price),
        web_search_per_call=_amount(pricing, "web_search", MICRO_CENTS)
        if provider in SEARCH_PROVIDERS
        else None,
    )


def _long_prices(pricing: Mapping[str, Any], has_write_price: bool) -> dict[str, int | None]:
    """Uzun girişteki zam. Bizde tek sınır var, başka koşula bağlı fiyat okunamaz sayılır."""
    overrides = pricing.get("overrides") or []
    if not overrides:
        return {}
    (override,) = overrides
    if set(override) - set(_LONG_FIELDS) - {"min_prompt_tokens"}:
        raise ValueError("bilinmeyen koşul")
    long = {field: _amount(override, name, PER_MTOK) for name, field in _LONG_FIELDS.items()}
    if not has_write_price:
        long["long_cache_write_per_mtok"] = None
    return {"long_above_tokens": int(override["min_prompt_tokens"]), **long}


def _required(pricing: Mapping[str, Any], name: str) -> int:
    amount = _amount(pricing, name, PER_MTOK)
    if amount is None:
        raise ValueError(name)
    return amount


def _amount(pricing: Mapping[str, Any], name: str, factor: int) -> int | None:
    """Yazan ama çevrilemeyen tutar hatadır, yoksa "ücreti yok" sanılırdı."""
    value = pricing.get(name)
    if value is None:
        return None
    amount = whole(Decimal(value), factor)
    if amount is None or amount < 0:
        raise ValueError(name)
    return amount
