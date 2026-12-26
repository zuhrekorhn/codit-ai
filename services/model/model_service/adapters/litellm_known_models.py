"""Sağlayıcıların modelleri LiteLLM'den (ports/known_models.py).

LiteLLM iki ayrı liste verir: anahtarın açtığı modeller ve bütün modellerin fiyat listesi. Fiyatlar
float okunmaz, listede yazdıkları gibi alınır ve mikro-cente yuvarlanmadan çevrilir.
"""

import asyncio
import json
import logging
import re
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, get_args

import httpx2
from codit_platform.http_client import ServiceClient, ServiceUnavailableError

from model_service.adapters.dollars import MICRO_CENTS, PER_MTOK, whole
from model_service.adapters.litellm import MasterKey
from model_service.domain.known_model import KnownKind, KnownModel, KnownModels, bare_name
from model_service.domain.managed_model import (
    SEARCH_PROVIDERS,
    VISION,
    WEB_SEARCH,
    PriceAmounts,
    Provider,
    can_search,
)
from model_service.domain.provider_key import KEY_PROVIDERS, KEY_SLOTS, KeySlot, model_prefix
from model_service.domain.selection import ReasoningEffort

logger = logging.getLogger(__name__)

# LiteLLM'in sağlayıcı adı. Model adının öneki de budur.
_PROVIDERS: dict[str, Provider] = {
    "openai": "openai",
    "anthropic": "anthropic",
    "gemini": "google",
    "deepseek": "deepseek",
}
_PREFIXES = {provider: prefix for prefix, provider in _PROVIDERS.items()}
# Sağlayıcının ikinci ve üçüncü anahtarı aynı modeli başka bir önekle çağırır (ADR 0010).
_SLOT_PROVIDERS: dict[str, Provider] = {
    model_prefix(KeySlot(provider, number)): provider
    for provider in KEY_PROVIDERS
    for number in KEY_SLOTS
}
# responses: yalnızca Responses ucunda çalışan modeller. Sohbet onlara bağlı değil.
_KINDS: dict[str, KnownKind] = {"chat": "text", "responses": "text", "image_generation": "image"}

# LiteLLM'in alanı ve katalogdaki yetenek.
_CAPABILITIES = {"supports_vision": VISION, "supports_function_calling": "tools"}
_EFFORTS: tuple[ReasoningEffort, ...] = get_args(ReasoningEffort)
_CACHE_PRICES = ("cache_read_input_token_cost", "cache_creation_input_token_cost")
_LONG_INPUT = re.compile(r"input_cost_per_token_above_(\d+)k_tokens")

type _Entry = Mapping[str, Any]
type _Key = tuple[Provider, str]


class LiteLLMKnownModels:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = ServiceClient(
            "litellm", base_url, auth=MasterKey(api_key), transport=transport
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def read(self) -> KnownModels:
        names, prices, source = await asyncio.gather(
            self._get("/v1/models"),
            # catalog_only: config.yaml'daki modellerin değiştirdiği satırlar gelmez.
            self._get("/public/litellm_model_cost_map?catalog_only=true"),
            self._get("/model/cost_map/source"),
        )
        # Fiyat listesi 5 MB. Ayrı iş parçacığında okunur, o sırada diğer istekler beklemez.
        return await asyncio.to_thread(_merged, names, prices, source, datetime.now(UTC))

    async def _get(self, path: str) -> bytes:
        response = await self._client.get(path)
        if response.status_code != 200:
            logger.error(
                "litellm.list_refused", extra={"path": path, "status": response.status_code}
            )
            raise ServiceUnavailableError(self._client.service)
        return response.content


def _merged(names: bytes, prices: bytes, source: bytes, now: datetime) -> KnownModels:
    priced = _priced(json.loads(prices, parse_float=Decimal))
    opened = _opened((item["id"] for item in json.loads(names)["data"]), priced)
    origin = json.loads(source)
    keys = sorted(opened | {key for key, entry in priced.items() if _is_ours(entry)})
    return KnownModels(
        tuple(
            _known(key, priced.get(key), key in opened, now)
            for key in keys
            if key not in priced or _is_ours(priced[key])
        ),
        _time(origin.get("loaded_at")),
        is_remote=origin.get("source") == "remote",
    )


def _priced(entries: Mapping[str, Any]) -> dict[_Key, _Entry]:
    """Fiyat listesinin bizim sağlayıcılarımıza ait satırları.

    Aynı model önekli ve öneksiz iki satırda olabilir (ör. DeepSeek), önekli olan geçerlidir.
    """
    found: dict[_Key, _Entry] = {}
    for name in sorted(entries, key=lambda name: "/" in name):
        entry = entries[name]
        provider = _PROVIDERS.get(entry.get("litellm_provider") or "")
        bare = name.removeprefix(f"{entry.get('litellm_provider')}/")
        # Kalan "/" görselin boyutu gibi bir eki gösterir (ör. "1024-x-1024/dall-e-3").
        if provider is not None and "/" not in bare:
            found[provider, bare] = entry
    return found


def _opened(names: Iterable[str], priced: Mapping[_Key, _Entry]) -> set[_Key]:
    """Anahtarlardan en az birinin açtığı modeller. Öneksiz ad config.yaml'da ayrıca tanımlanmış
    bir modeldir."""
    found: set[_Key] = set()
    for name in names:
        prefix, slash, bare = name.partition("/")
        if slash and prefix in _SLOT_PROVIDERS and bare != "*":
            found.add((_SLOT_PROVIDERS[prefix], bare))
        elif not slash:
            found |= {(provider, name) for provider in _PREFIXES if (provider, name) in priced}
    return found


def _is_ours(entry: _Entry) -> bool:
    """Metin ya da görsel modeli mi? Ses üreten sohbet modelleri de elenir."""
    is_audio = "audio" in (entry.get("supported_output_modalities") or ())
    return entry.get("mode") in _KINDS and not is_audio


def _known(key: _Key, entry: _Entry | None, is_available: bool, now: datetime) -> KnownModel:
    provider, bare = key
    entry = entry or {}
    mode = entry.get("mode")
    kind = _KINDS.get(mode or "")
    entry, changes_at = _with_schedule(entry, kind, provider, now)
    price = _price(entry, kind, provider)
    return KnownModel(
        provider=provider,
        gateway_model_name=f"{_PREFIXES[provider]}/{bare}",
        kind=kind,
        is_available=is_available,
        # Görsel yolu yalnızca OpenAI'ın modelleriyle çalışıyor (adapters/litellm_images.py).
        is_supported=mode == "chat" or (kind == "image" and provider == "openai"),
        capabilities=_capabilities(entry, provider, price) if kind == "text" else (),
        reasoning_efforts=_efforts(entry, kind, key),
        max_input_tokens=_count(entry.get("max_input_tokens")),
        max_output_tokens=_count(entry.get("max_output_tokens")),
        price=price,
        is_price_complete=price is not None and _is_complete(entry, kind, provider),
        price_changes_at=changes_at,
        has_off_peak_price=bool(entry.get("off_peak_pricing")),
        closes_at=_day(entry.get("deprecation_date")),
        successor=_successor(entry, provider),
    )


def _with_schedule(
    entry: _Entry, kind: KnownKind | None, provider: Provider, now: datetime
) -> tuple[_Entry, datetime | None]:
    """Satırın bugünkü hali ve fiyatının değişeceği ilk gün.

    LiteLLM günü gelen fiyatı listeye hemen yazmıyor, liste yenilenince de eskisine dönüyor. Bu
    yüzden burada uygulanır. Yalnızca bizim tutmadığımız bir ücret değişecekse gün bildirilmez.
    """
    dated = [
        (start, change)
        for change in entry.get("scheduled_pricing") or ()
        if (start := _time(change.get("effective_at"))) is not None
    ]
    dated.sort(key=lambda pair: pair[0])
    for start, change in dated:
        # Boş (null) yazılan ücret o gün kalkar.
        changed = {**entry, **change}
        if start > now and _price(changed, kind, provider) != _price(entry, kind, provider):
            return entry, start
        entry = changed
    return entry, None


def _price(entry: _Entry, kind: KnownKind | None, provider: Provider) -> PriceAmounts | None:
    return _image_price(entry) if kind == "image" else _text_price(entry, provider)


def _is_complete(entry: _Entry, kind: KnownKind | None, provider: Provider) -> bool:
    """Listede yazan ama çevrilemeyen bir tutar var mı?"""
    if kind == "image":
        # Giriş ve çıkış okunamazsa fiyat zaten bilinmiyor sayılır.
        return True
    above = [
        f"_above_{match[1]}k_tokens" for name in entry if (match := _LONG_INPUT.fullmatch(name))
    ]
    names = [f"{name}{part}" for name in _CACHE_PRICES for part in ("", *above)]
    has_search = provider in SEARCH_PROVIDERS and bool(entry.get("search_context_cost_per_query"))
    return all(
        entry.get(name) is None or _per_mtok(entry, name) is not None for name in names
    ) and (not has_search or _search_price(entry) is not None)


def _successor(entry: _Entry, provider: Provider) -> str | None:
    """Yerine önerilen model. Listede önekli de öneksiz de yazıyor, hep önekli döner."""
    name = entry.get("successor_model")
    return f"{_PREFIXES[provider]}/{bare_name(name)}" if name else None


def _capabilities(entry: _Entry, provider: Provider, price: PriceAmounts | None) -> tuple[str, ...]:
    found = [name for field, name in _CAPABILITIES.items() if entry.get(field)]
    if price is not None and can_search("text", provider, price):
        found.append(WEB_SEARCH)
    return tuple(found)


def _efforts(entry: _Entry, kind: KnownKind | None, key: _Key) -> tuple[ReasoningEffort, ...]:
    if kind is None:
        return _EFFORTS
    if kind == "image" or not entry.get("supports_reasoning"):
        return ()
    refused: set[ReasoningEffort] = set()
    if not _can_stop_thinking(entry, key):
        refused.add("none")
    if entry.get("supports_low_reasoning_effort") is False:
        refused.add("low")
    if key[0] == "deepseek":
        # DeepSeek medium ayarını en uzun düşünmeye çeviriyor, varsayılanı da o.
        refused.add("medium")
    if key[0] == "anthropic" and not entry.get("supports_adaptive_thinking"):
        # Claude 4.5 düşünmeye sabit bir pay ayırır (low 1.024, medium 2.048 token) ve cevap sınırı
        # bundan büyük değilse isteği reddeder. Misafirin sınırı 1.000 token.
        refused.update(("low", "medium"))
    # Yalnızca belirli düzeyleri kabul eden modelde liste yazar (ör. gpt-5-pro için high).
    levels = entry.get("reasoning_effort_levels") or _EFFORTS
    return tuple(effort for effort in _EFFORTS if effort in levels and effort not in refused)


def _can_stop_thinking(entry: _Entry, key: _Key) -> bool:
    """OpenAI ve Google'da bunu listede açıkça yazan model kapatabilir.

    LiteLLM yeni Gemini modellerinde none ayarını reddetmez, en kısa düşünmeye çevirir. Ayar
    gösterilseydi yönetici düşünmenin kapandığını sanırdı. Gemini 2.5 Flash ise gerçekten kapatır,
    ama listede bu yazmıyor.
    """
    provider, bare = key
    flag = entry.get("supports_none_reasoning_effort")
    if provider == "google" and bare.startswith("gemini-2.5-flash"):
        return flag is not False
    if provider in ("openai", "google"):
        return flag is True
    return not entry.get("thinking_always_on")


def _text_price(entry: _Entry, provider: Provider) -> PriceAmounts | None:
    input_price = _per_mtok(entry, "input_cost_per_token")
    output_price = _per_mtok(entry, "output_cost_per_token")
    if input_price is None or output_price is None:
        return None
    # config.yaml'da ayrıca tanımlanmış modelin satırında kullanılmayan sınırlar null durur.
    limits = [
        match[1]
        for name, value in entry.items()
        if value is not None and (match := _LONG_INPUT.fullmatch(name))
    ]
    if len(limits) > 1:
        # Bizde tek bir zam sınırı var. İlki yazılsaydı sonrakiler eksik ücretlendirilirdi.
        return None
    above = f"_above_{limits[0]}k_tokens" if limits else None
    long_input = _per_mtok(entry, f"input_cost_per_token{above}") if above else None
    long_output = _per_mtok(entry, f"output_cost_per_token{above}") if above else None
    if above and (long_input is None or long_output is None):
        return None
    return PriceAmounts(
        input_per_mtok=input_price,
        output_per_mtok=output_price,
        cache_read_per_mtok=_per_mtok(entry, "cache_read_input_token_cost"),
        cache_write_per_mtok=_per_mtok(entry, "cache_creation_input_token_cost"),
        unit=None,
        unit_price=None,
        long_above_tokens=int(limits[0]) * 1000 if limits else None,
        long_input_per_mtok=long_input,
        long_output_per_mtok=long_output,
        long_cache_read_per_mtok=_per_mtok(entry, f"cache_read_input_token_cost{above}")
        if above
        else None,
        long_cache_write_per_mtok=_per_mtok(entry, f"cache_creation_input_token_cost{above}")
        if above
        else None,
        web_search_per_call=_search_price(entry) if provider in SEARCH_PROVIDERS else None,
    )


def _image_price(entry: _Entry) -> PriceAmounts | None:
    input_price = _per_mtok(entry, "input_cost_per_token")
    output_price = _per_mtok(entry, "output_cost_per_image_token")
    if input_price is None or output_price is None:
        return None
    return PriceAmounts(input_price, output_price, None, None, None, None)


def _search_price(entry: _Entry) -> int | None:
    """Aramanın fiyatı arama boyutuna göre değişiyorsa tek bir fiyat yazılamaz."""
    prices = set((entry.get("search_context_cost_per_query") or {}).values())
    return whole(prices.pop(), MICRO_CENTS) if len(prices) == 1 else None


def _per_mtok(entry: _Entry, name: str) -> int | None:
    return whole(entry.get(name), PER_MTOK)


def _count(value: Decimal | int | None) -> int | None:
    return None if value is None else int(value)


def _time(value: str | None) -> datetime | None:
    """Saati yazmayan ya da okunamayan zaman bilinmiyor sayılır. Dilim yoksa UTC'dir."""
    try:
        if value is None or _day(value) is not None:
            return None
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _day(value: str | None) -> date | None:
    """Okunamayan tarih bilinmiyor sayılır, tek satır yüzünden bütün liste düşmez."""
    try:
        return None if value is None else date.fromisoformat(value)
    except ValueError:
        return None
