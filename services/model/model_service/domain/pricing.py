"""Fiyat ve maliyet hesabı (services/model/SCHEMA.md). Tutarlar USD mikro-cent, hep tam sayı."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

TOKENS_PER_PRICE = 1_000_000

# Sistem promptunun tahmindeki payı. Sabittir, metin biraz değişince tutarlar oynamaz.
SYSTEM_PROMPT_TOKENS = 500
# Her mesajın rolü ve ayraçları da modele token olarak gider.
TOKENS_PER_MESSAGE = 10
# Metnin gerçek token sayısını yalnızca sağlayıcı bilir. Her 2 baytı 1 token saymak düz metinde
# yüksek bir tahmindir, ama kesin üst sınır değildir (docs/STATUS.md, açık sorular).
BYTES_PER_TOKEN = 2


@dataclass(frozen=True)
class LongInputPrice:
    """Giriş above_tokens'ı geçince isteğin tamamına uygulanan zamlı fiyat."""

    above_tokens: int
    input_per_mtok: int
    output_per_mtok: int
    cache_read_per_mtok: int | None
    cache_write_per_mtok: int | None


@dataclass(frozen=True)
class TokenPrice:
    """Bir modelin belli bir andan sonra geçerli olan fiyatı, 1 milyon token için."""

    input_per_mtok: int
    output_per_mtok: int
    cache_read_per_mtok: int | None
    cache_write_per_mtok: int | None
    valid_from: datetime
    # None, modelin uzun girişte zammı yok demektir.
    long_input: LongInputPrice | None = None

    def for_input(self, input_tokens: int) -> "TokenPrice":
        """Bu uzunluktaki girişe uygulanan fiyat. Tam sınırdaki giriş normal fiyattadır."""
        long = self.long_input
        if long is None or input_tokens <= long.above_tokens:
            return self
        return TokenPrice(
            long.input_per_mtok,
            long.output_per_mtok,
            long.cache_read_per_mtok,
            long.cache_write_per_mtok,
            self.valid_from,
        )


def _divide_up(value: int, divisor: int) -> int:
    """Tam sayıyla böler ve yukarı yuvarlar. float kullanılmaz, büyük tutarda hata yapardı."""
    return -(-value // divisor)


def token_cost(*parts: tuple[int, int]) -> int:
    """(token sayısı, 1 milyon token'ın fiyatı) çiftlerinin toplam maliyeti.

    Önce toplanır, sonra bir kez yuvarlanır. Her parça ayrı yuvarlansaydı tutar şişerdi.
    """
    return _divide_up(sum(tokens * price for tokens, price in parts), TOKENS_PER_PRICE)


def worst_case_cost(input_tokens: int, output_tokens: int, prices: Iterable[TokenPrice]) -> int:
    """Verilen fiyatlardan en pahalısıyla maliyet. Giriş önbelleğe yazılabilir, o da sayılır."""
    return max(
        token_cost(
            (input_tokens, max(price.input_per_mtok, price.cache_write_per_mtok or 0)),
            (output_tokens, price.output_per_mtok),
        )
        for price in (price.for_input(input_tokens) for price in prices)
    )


def price_at(prices: Iterable[TokenPrice], moment: datetime) -> TokenPrice | None:
    """O an geçerli olan fiyat: başlamış olanların en yenisi. Hiçbiri başlamadıysa None."""
    started = (price for price in prices if price.valid_from <= moment)
    return max(started, key=lambda price: price.valid_from, default=None)


def prices_until(
    prices: Iterable[TokenPrice], now: datetime, until: datetime
) -> tuple[TokenPrice, ...]:
    """Şu anki fiyat ve until anına kadar başlayacak olanlar. Şu anki fiyat yoksa boş döner."""
    ordered = sorted(prices, key=lambda price: price.valid_from)
    current = price_at(ordered, now)
    if current is None:
        return ()
    return (current, *(price for price in ordered if now < price.valid_from <= until))


def estimate_message_tokens(text: str) -> int:
    """Tek bir mesajın tahmini token sayısı, bilerek yüksek."""
    return TOKENS_PER_MESSAGE + _divide_up(len(text.encode()), BYTES_PER_TOKEN)


def estimate_input_tokens(texts: Iterable[str]) -> int:
    """Mesajların ve sistem promptunun tahmini token sayısı."""
    return SYSTEM_PROMPT_TOKENS + sum(estimate_message_tokens(text) for text in texts)
