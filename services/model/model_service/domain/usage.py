"""Biten cevabın token sayıları ve gerçek maliyeti (services/model/SCHEMA.md)."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Self

from model_service.domain.pricing import TokenPrice, token_cost

# Yarıda kesilen cevabın token'larını biz sayarız. Her 4 baytı 1 token saymak bilerek düşük bir
# tahmindir. Rezervden önceki tahmin ise bilerek yüksektir (pricing.BYTES_PER_TOKEN).
BYTES_PER_TOKEN_LOW = 4
# Tutarım LiteLLM'inkinden bu orandan çok ayrılırsa (yüzde 5) fiyatım eskimiş olabilir.
COST_GAP_DIVISOR = 20


@dataclass(frozen=True)
class TokenUsage:
    """Cevabın token sayıları. Önbellek token'ları (okunan ve yazılan) girişin içindedir.

    Düşünme token'ları da çıkışın içindedir, bu yüzden maliyete ayrıca eklenmez. Sağlayıcı
    bildirmediyse None olur, 0 ise modelin düşünmediği kesindir.
    """

    input_tokens: int
    output_tokens: int
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0
    reasoning_tokens: int | None = None
    # True ise sayıları sağlayıcı değil LiteLLM metinden tahmin etti. Düşünme bu sayılarda yoktur.
    counted_by_gateway: bool = False
    # True ise sağlayıcı sayı göndermedi, sayılar katalogdan geldi: görselin token'ı boyut
    # tablosundan, metninki tipik girişten (contracts/events/README.md, no_usage_reported).
    estimated_from_catalog: bool = False
    # Ücreti alınan web araması sayısı. Aramaların getirdiği metin input_tokens'ın içindedir.
    web_search_calls: int = 0


def usage_cost(usage: TokenUsage, price: TokenPrice) -> int:
    """Cevabın gerçek maliyeti, web aramaları dahil.

    Önbellek fiyatı yoksa o token'lar giriş fiyatıyla hesaplanır.
    """
    price = price.for_input(usage.input_tokens)
    cache_tokens = usage.cached_input_tokens + usage.cache_write_tokens
    cache_read = price.cache_read_per_mtok
    cache_write = price.cache_write_per_mtok
    return SearchSpending.of(usage.web_search_calls, price).cost + token_cost(
        # Sağlayıcı girişten çok önbellek bildirirse kalan giriş eksiye düşmez.
        (max(usage.input_tokens - cache_tokens, 0), price.input_per_mtok),
        # 0 geçerli bir fiyattır, bu yüzden "or" değil None kontrolü.
        (usage.cached_input_tokens, price.input_per_mtok if cache_read is None else cache_read),
        (usage.cache_write_tokens, price.input_per_mtok if cache_write is None else cache_write),
        (usage.output_tokens, price.output_per_mtok),
    )


def costs_differ(cost: int, gateway_cost: int) -> bool:
    return abs(cost - gateway_cost) * COST_GAP_DIVISOR > max(cost, gateway_cost)


@dataclass(frozen=True)
class SearchSpending:
    """Cevaptaki web aramalarının ücreti. cost'un içindedir, ona ayrıca eklenmez."""

    calls: int = 0
    cost: int = 0
    # Bir aramanın fiyatının kopyası. Arama yapılmadıysa None.
    per_call: int | None = None

    @classmethod
    def of(cls, calls: int, price: TokenPrice) -> Self:
        """Arama fiyatı olmayan modelde arama açılmaz (selection.searches)."""
        if calls == 0:
            return cls()
        per_call = price.web_search_per_call or 0
        return cls(calls, calls * per_call, per_call)


NO_SEARCH = SearchSpending()


def count_interrupted(
    texts: Iterable[str], output: str, web_search_calls: int = 0, image_tokens: int = 0
) -> TokenUsage:
    """Yarıda kesilen cevabın tahmini sayıları. texts modele giden bütün metinlerdir.

    Aramaların getirdiği metin burada sayılmaz, uzunluğunu bilmiyoruz. Tahmini ek tutara yazılır.
    """
    text_tokens = sum(len(text.encode()) for text in texts) // BYTES_PER_TOKEN_LOW
    return TokenUsage(
        input_tokens=text_tokens + image_tokens,
        output_tokens=len(output.encode()) // BYTES_PER_TOKEN_LOW,
        web_search_calls=web_search_calls,
    )
