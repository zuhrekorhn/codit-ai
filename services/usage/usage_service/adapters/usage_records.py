"""Kullanım kaydının PostgreSQL'e yazılması (ports/usage_records.py'nin gerçek hali)."""

import dataclasses
import uuid

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import Insert, insert
from sqlalchemy.ext.asyncio import AsyncSession

from usage_service.adapters.tables import usage_daily, usage_daily_keys, usage_records
from usage_service.domain.cost import UNKNOWN_COST
from usage_service.domain.usage_record import UsageRecord

# Özet satırındaki toplamlar.
DAY_TOTALS = (
    "request_count",
    "failed_count",
    "input_tokens",
    "output_tokens",
    "unit_count",
    "total_cost",
    "platform_cost",
    "estimated_cost",
    "unknown_cost_count",
    "media_count",
    "web_search_calls",
    "web_search_cost",
    "cacheable_input_tokens",
    "cached_input_tokens",
    "cache_write_tokens",
    "cache_saving",
)


def add_to_existing_day(statement: Insert) -> Insert:
    """Özet satırı zaten varsa sayılar üstüne eklenir. Toplamayı PostgreSQL yapar, bu yüzden
    aynı anda gelen iki kayıt birbirinin sayısını ezmez."""
    return statement.on_conflict_do_update(
        index_elements=["usage_date", "workspace_id", "model_id"],
        set_={name: usage_daily.c[name] + statement.excluded[name] for name in DAY_TOTALS}
        | {"updated_at": func.now()},
    )


class SqlUsageRecords:
    """Çağıranın session'ıyla yazar, commit etmez."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, record: UsageRecord) -> bool:
        # Kaydın alanları tablonun sütunlarıyla aynı adı taşır.
        fields = dataclasses.asdict(record) | {
            "key_costs": [
                {"key_id": str(item.key_id), "cost": item.cost} for item in record.key_costs
            ]
        }
        statement = (
            insert(usage_records)
            .values(id=uuid.uuid4(), **fields)
            .on_conflict_do_nothing(index_elements=["source", "ref_id"])
            .returning(usage_records.c.id)
        )
        return (await self._session.execute(statement)).first() is not None

    async def add_to_day(self, record: UsageRecord) -> None:
        # Yönlendirme ve özet birer istek değil, kullanıcının mesajı için arkada yapılan işlerdir.
        # Tutarları toplanır ama sayılmazlar, yoksa panelde yönetici denemesi gibi görünürlerdi.
        counted = 0 if record.purpose in ("route", "summary") else 1
        # Yönlendirmenin tutarı çok küçüktür, eksik kalması panelde uyarı olarak gösterilmez.
        is_unknown = UNKNOWN_COST in record.cost_notes and record.purpose != "route"
        moved = record.fallback_from_cost
        answer = {
            "model_id": record.model_id,
            "request_count": counted,
            "failed_count": counted if record.status == "failed" else 0,
            "input_tokens": record.input_tokens or 0,
            "output_tokens": record.output_tokens or 0,
            "unit_count": record.unit_count or 0,
            "total_cost": record.cost - moved,
            "platform_cost": record.platform_cost - moved,
            "estimated_cost": record.estimated_cost - moved,
            "unknown_cost_count": 1 if is_unknown else 0,
            "media_count": 1 if record.source == "media" and record.status == "completed" else 0,
            "web_search_calls": record.web_search_calls,
            "web_search_cost": record.web_search_cost,
            "cacheable_input_tokens": record.cache.input_tokens,
            "cached_input_tokens": record.cache.read_tokens,
            "cache_write_tokens": record.cache.write_tokens,
            "cache_saving": record.cache.saving,
        }
        rows = [answer]
        if moved:
            # İlk modelin satırına yalnızca tutarı eklenir, istek cevabı veren modelde sayılır.
            rows.append(
                dict.fromkeys(DAY_TOTALS, 0)
                | {"model_id": record.fallback_from_model_id}
                | dict.fromkeys(("total_cost", "platform_cost", "estimated_cost"), moved)
            )
        # Birbirine yedek iki modelin kayıtları ortak satırları aynı sırada kilitlesin.
        for row in sorted(rows, key=lambda row: str(row["model_id"])):
            statement = insert(usage_daily).values(
                id=uuid.uuid4(),
                usage_date=record.usage_date,
                workspace_id=record.workspace_id,
                **row,
            )
            await self._session.execute(add_to_existing_day(statement))

    async def add_to_keys(self, record: UsageRecord) -> None:
        # Aynı anda yazan iki kayıt ortak satırları aynı sırada kilitlesin.
        for item in sorted(record.key_costs, key=lambda item: item.key_id):
            statement = insert(usage_daily_keys).values(
                usage_date=record.usage_date, key_id=item.key_id, total_cost=item.cost
            )
            await self._session.execute(
                statement.on_conflict_do_update(
                    index_elements=["usage_date", "key_id"],
                    set_={
                        "total_cost": usage_daily_keys.c.total_cost + statement.excluded.total_cost,
                        "updated_at": func.now(),
                    },
                )
            )
