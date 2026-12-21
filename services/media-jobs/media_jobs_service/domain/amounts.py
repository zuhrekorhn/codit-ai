"""Bir görsel işinin sonucuna göre tutarları (contracts/events/README.md, "Maliyet notları").

cost bilinen sağlayıcı ücretidir, tamamlanan görselde kullanıcıdan bu düşer. platform_cost
tahmindir ve kullanıcıdan alınmaz. Aynı tutar ikisine birden yazılmaz.
"""

from dataclasses import dataclass
from typing import Literal

from media_jobs_service.domain.job import ErrorCode, PriceCopy
from media_jobs_service.domain.pricing import token_cost

Outcome = Literal["completed"] | ErrorCode


@dataclass(frozen=True)
class Usage:
    """Sağlayıcının bildirdiği token sayıları. 0 ya da boş sayı bildirilmedi demektir: her
    istekte en az bir metin token'ı ve bir görsel token'ı vardır."""

    input_tokens: int | None
    output_tokens: int | None

    @property
    def input(self) -> int | None:
        return self.input_tokens if self.input_tokens else None

    @property
    def output(self) -> int | None:
        return self.output_tokens if self.output_tokens else None


NO_USAGE = Usage(None, None)


@dataclass(frozen=True)
class Amounts:
    cost: int
    platform_cost: int
    input_tokens: int | None
    output_tokens: int | None
    cost_notes: tuple[str, ...]
    usage_estimated: bool = False
    # Birim fiyatında ücretlendirilen miktar. Token fiyatında ve bilinmiyorsa boş.
    unit_count: int | None = None


def amounts(outcome: Outcome, price: PriceCopy, usage: Usage = NO_USAGE, files: int = 1) -> Amounts:
    """Sonucun tutarları. files birim fiyatında tamamlanan dosya sayısıdır."""
    if outcome == "not_started":
        return Amounts(0, 0, None, None, ())
    if outcome == "provider_error":
        return Amounts(0, 0, None, None, ("cost_unknown",))
    if outcome in ("timeout", "interrupted"):
        return Amounts(0, price.typical_cost, None, None, ("cost_unknown",))
    if price.pricing == "unit":
        return _unit_amounts(outcome, price, files)
    if outcome == "rejected":
        return Amounts(0, _typical_input_cost(price), None, None, ("cost_unknown",))
    if outcome == "completed":
        return _completed(price, usage)
    return _save_failed(price, usage)


def _prices(price: PriceCopy) -> tuple[int, int, int, int]:
    """Token fiyatının dört sayısı. Tablonun kuralı (ck_tbl_media_jobs_pricing_fields) dördünü
    de dolu tutar."""
    prices = (
        price.input_per_mtok,
        price.output_per_mtok,
        price.typical_input_tokens,
        price.expected_output_tokens,
    )
    per_input, per_output, typical_input, expected_output = prices
    if per_input is None or per_output is None or typical_input is None or expected_output is None:
        raise ValueError("Token fiyatının kopyası eksik")
    return per_input, per_output, typical_input, expected_output


def _typical_input_cost(price: PriceCopy) -> int:
    per_input, _, typical_input, _ = _prices(price)
    return token_cost((typical_input, per_input))


def _completed(price: PriceCopy, usage: Usage) -> Amounts:
    per_input, per_output, typical_input, expected_output = _prices(price)
    if usage.output is None:
        # Görsel token'ı gelmedi. Görselin token'ı boyut ve kaliteyle sabit, tablodan alınır.
        return Amounts(
            price.typical_cost,
            0,
            typical_input,
            expected_output,
            ("no_usage_reported",),
            usage_estimated=True,
        )
    input_tokens = usage.input if usage.input is not None else typical_input
    cost = token_cost((input_tokens, per_input), (usage.output, per_output))
    if usage.input is None:
        return Amounts(
            cost, 0, input_tokens, usage.output, ("no_usage_reported",), usage_estimated=True
        )
    return Amounts(cost, 0, input_tokens, usage.output, ())


def _save_failed(price: PriceCopy, usage: Usage) -> Amounts:
    per_input, per_output, typical_input, _ = _prices(price)
    if usage.output is None:
        return Amounts(0, price.typical_cost, None, None, ("cost_unknown",))
    if usage.input is None:
        # Görselin ücreti bilinir, metninki tahmindir.
        return Amounts(
            token_cost((usage.output, per_output)),
            token_cost((typical_input, per_input)),
            None,
            usage.output,
            ("cost_unknown",),
        )
    cost = token_cost((usage.input, per_input), (usage.output, per_output))
    return Amounts(cost, 0, usage.input, usage.output, ())


def _unit_amounts(outcome: Outcome, price: PriceCopy, files: int) -> Amounts:
    if price.unit_price is None:
        raise ValueError("Birim fiyatının kopyası eksik")
    if outcome in ("completed", "save_failed"):
        # Birim fiyatında sağlayıcının ücreti dosya sayısından bellidir.
        return Amounts(price.unit_price * files, 0, None, None, (), unit_count=files)
    # rejected: reddedilen isteğin ücreti henüz bilinmiyor (#350).
    return Amounts(0, 0, None, None, ("cost_unknown",))
