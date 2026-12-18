"""Bir kaydın tutarı: ne kadarını platform ödedi, ne kadarı tahmin, neden (SCHEMA.md).

Tutarlar USD mikro-cent.
"""

from dataclasses import dataclass
from typing import Literal

UNKNOWN_COST = "cost_unknown"


@dataclass(frozen=True)
class Cost:
    """platform ve estimated, total'ın içindedir. İkisi aynı parayı da sayabilir, toplanmazlar."""

    total: int
    platform: int
    estimated: int


def split_cost(
    answer_cost: int,
    extra_cost: int,
    *,
    status: Literal["completed", "failed"],
    is_trial: bool,
    usage_estimated: bool,
) -> Cost:
    """answer_cost olaydaki cost, extra_cost ona eklenen platform_cost'tur.

    extra_cost her zaman tahmindir. Hatanın ve misafirin parasını kimse ödemez, bu yüzden
    onlarda tutarın tamamı platform gideridir.
    """
    total = answer_cost + extra_cost
    return Cost(
        total=total,
        platform=total if status == "failed" or is_trial else extra_cost,
        estimated=extra_cost + (answer_cost if usage_estimated else 0),
    )


def missing_notes(
    *,
    status: Literal["completed", "failed"],
    finish_reason: str | None,
    input_tokens: int | None,
    output_tokens: int | None,
    usage_estimated: bool,
    reasoning_effort: str | None,
    has_fallback: bool,
) -> tuple[str, ...]:
    """cost_notes taşımayan eski olayın notları (contracts/events/README.md, Maliyet notları).

    Kuralın SQL hali eski kayıtları dolduran migration'dadır. Emin olunmayan tutar kesin
    görünmez, "bilinmiyor" sayılır.
    """
    if status == "failed" and output_tokens is None:
        notes = [UNKNOWN_COST]
    elif usage_estimated:
        # Düşünmenin tutarı eski olayda yok. Ayar boşsa model düşünmüş olabilir.
        notes = ["counted_text", *([] if reasoning_effort == "none" else [UNKNOWN_COST])]
    elif finish_reason == "cancelled" and input_tokens == 0 and output_tokens == 0:
        # Metinden önce durduruldu. Önceki denemelerin harcaması olayda yazmaz.
        notes = [UNKNOWN_COST]
    else:
        notes = []
    if has_fallback:
        notes = [*(note for note in notes if note != UNKNOWN_COST), "failed_attempt", UNKNOWN_COST]
    return tuple(notes)
