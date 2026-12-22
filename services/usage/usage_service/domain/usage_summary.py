"""Dashboard'un özeti: aynı satırların toplamı, günleri ve modelleri."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, fields
from datetime import date, datetime

from usage_service.domain.date_range import DateRange


@dataclass(frozen=True, kw_only=True)
class UsageTotals:
    """Tutarlar USD mikro-cent. Yönetici denemeleri tutarlara ve token'lara girer, request_count
    ile failed_count'a girmez."""

    request_count: int = 0
    failed_count: int = 0
    admin_count: int = 0
    # request_count'un içindedir: tamamlanan görsel ve video istekleri.
    media_count: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_cost: int = 0
    platform_cost: int = 0
    estimated_cost: int = 0
    admin_cost: int = 0
    unknown_cost_count: int = 0
    # Aramaların ücreti total_cost'un içindedir.
    web_search_calls: int = 0
    web_search_cost: int = 0
    # Önbellek sayılarına yönetici denemeleri girmez. cache_saving eksi olabilir.
    cacheable_input_tokens: int = 0
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0
    cache_saving: int = 0


@dataclass(frozen=True, kw_only=True)
class DayModelUsage(UsageTotals):
    """Bir modelin bir gündeki toplamı. Model seçilmeden oluşan hatalarda model_id None."""

    date: date
    model_id: uuid.UUID | None


@dataclass(frozen=True, kw_only=True)
class DayUsage(UsageTotals):
    date: date


@dataclass(frozen=True, kw_only=True)
class ModelUsage(UsageTotals):
    model_id: uuid.UUID | None


@dataclass(frozen=True)
class UsageSummary:
    totals: UsageTotals
    days: tuple[DayUsage, ...]
    models: tuple[ModelUsage, ...]
    # En yeni kaydın zamanı, aralığa bağlı değildir. Hiç kayıt yoksa None.
    last_record_at: datetime | None


def summarize(
    days: DateRange, rows: Sequence[DayModelUsage], last_record_at: datetime | None
) -> UsageSummary:
    """Üç toplam da aynı satırlardan çıkar, bu yüzden birbirini her zaman tutar."""
    models = [
        ModelUsage(model_id=model_id, **_sums([row for row in rows if row.model_id == model_id]))
        for model_id in {row.model_id for row in rows}
    ]
    return UsageSummary(
        totals=UsageTotals(**_sums(rows)),
        days=tuple(
            DayUsage(date=day, **_sums([row for row in rows if row.date == day]))
            for day in days.days()
        ),
        # Tutarı eşit olanların sırası her istekte aynı kalsın diye kimliğe de bakılır.
        models=tuple(sorted(models, key=lambda model: (-model.total_cost, str(model.model_id)))),
        last_record_at=last_record_at,
    )


def _sums(rows: Sequence[UsageTotals]) -> dict[str, int]:
    return {
        field.name: sum(getattr(row, field.name) for row in rows) for field in fields(UsageTotals)
    }
