"""Admin'in yönettiği modellerin PostgreSQL'deki hali (ports/managed_models.py)."""

import dataclasses
import uuid
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import ColumnElement, Row, delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import (
    audit_logs,
    model_image_options,
    model_prices,
    models,
    routing_rules,
)
from model_service.adapters.thinking_counts import average_thinking, thinking_answers
from model_service.domain.image_options import ASPECTS, QUALITIES, ImageOption
from model_service.domain.managed_model import (
    Actor,
    GatewayModelTakenError,
    ManagedModel,
    ModelCodeTakenError,
    ModelNotFoundError,
    NewModel,
    Price,
    PriceAmounts,
    Provider,
    ThinkingAverage,
)
from model_service.domain.price_history import PriceExistsError
from model_service.domain.provider_change import ProviderChange
from model_service.domain.selection import ModelKind, ModelStatus

# Benzersizlik kuralının adı ve karşılığı olan hata (tables.py).
_CONSTRAINTS: dict[str | None, type[Exception]] = {
    "uq_tbl_models_code": ModelCodeTakenError,
    "uq_tbl_models_gateway_gateway_model_name": GatewayModelTakenError,
    "uq_tbl_model_prices_model_id_valid_from": PriceExistsError,
}

# Denetim kaydına yazılan alanlar. Açılma ve kapanma zamanını kaydın kendi zamanı zaten söyler.
_AUDITED = (
    "display_name",
    "gateway_model_name",
    "capabilities",
    "context_window",
    "max_output_tokens",
    "reasoning_effort",
    "status",
    "closed_with_provider",
)
_CHANGEABLE = (*_AUDITED, "activated_at", "deactivated_at")


class SqlManagedModels:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def all(
        self, *, status: ModelStatus | None, kind: ModelKind | None
    ) -> list[ManagedModel]:
        filters = []
        if status is not None:
            filters.append(models.c.status == status)
        if kind is not None:
            filters.append(models.c.kind == kind)
        async with AsyncSession(self._engine) as session:
            return await _load(session, *filters)

    async def get(self, model_id: uuid.UUID) -> ManagedModel:
        async with AsyncSession(self._engine) as session:
            return await _load_one(session, model_id)

    async def add(self, actor: Actor, model: NewModel) -> ManagedModel:
        model_id = uuid.uuid4()
        fields = dataclasses.asdict(model)
        price = fields.pop("price")
        fields["status"] = "test"
        async with AsyncSession(self._engine) as session, session.begin():
            # Önce "var mı" diye bakılmaz, iki istek aynı anda gelirse ikisi de yok görürdü.
            try:
                await session.execute(insert(models).values(id=model_id, **fields))
            except IntegrityError as error:
                raise constraint_error(error) from None
            await session.execute(
                insert(model_prices).values(
                    id=uuid.uuid4(),
                    model_id=model_id,
                    valid_from=func.now(),
                    created_by=actor.user_id,
                    **price,
                )
            )
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=actor.user_id,
                actor_roles=actor.roles,
                action="model.created",
                target_type="model",
                target_id=str(model_id),
                after=fields | {"price": price},
            )
            return await _load_one(session, model_id)

    async def change(
        self,
        actor: Actor,
        model_id: uuid.UUID,
        action: str,
        apply: Callable[[ManagedModel], ManagedModel],
    ) -> ManagedModel:
        async with AsyncSession(self._engine) as session, session.begin():
            # Önce satır kilitlenir, model ve kuralları kilitten sonra ayrı sorguyla okunur.
            # Aynı sorguda okunsaydı beklerken yazılan kural görülmezdi (READ COMMITTED).
            await session.execute(
                select(models.c.id).where(models.c.id == model_id).with_for_update()
            )
            before = await _load_one(session, model_id)
            after = apply(before)
            if after == before:
                return before
            await _write(session, actor, action, before, after)
            return await _load_one(session, model_id)

    async def change_provider(
        self,
        actor: Actor,
        provider: Provider,
        action: str,
        apply: Callable[[list[ManagedModel]], ProviderChange],
    ) -> ProviderChange:
        async with AsyncSession(self._engine) as session, session.begin():
            # Kural yazan uç da satırları kimlik sırasıyla kilitler, ikisi birbirini kilitlemez.
            # Kurallar change'deki gibi kilitten sonra okunur.
            await session.execute(
                select(models.c.id)
                .where(models.c.provider == provider)
                .order_by(models.c.id)
                .with_for_update()
            )
            before = {
                model.id: model for model in await _load(session, models.c.provider == provider)
            }
            change = apply(list(before.values()))
            for model in change.changed:
                await _write(session, actor, action, before[model.id], model)
            return change


async def _write(
    session: AsyncSession, actor: Actor, action: str, before: ManagedModel, after: ManagedModel
) -> None:
    """Modelin yeni halini ve denetim kaydını yazar. Satırı çağıran kilitlemiştir."""
    try:
        await session.execute(
            update(models)
            .where(models.c.id == after.id)
            .values(updated_at=func.now(), **_fields(after, _CHANGEABLE))
        )
    except IntegrityError as error:
        raise constraint_error(error) from None
    audited_before, audited_after = _fields(before, _AUDITED), _fields(after, _AUDITED)
    if after.image_options != before.image_options:
        await _replace_image_options(session, actor, after.id, after.image_options)
        audited_before["image_options"] = _option_fields(before.image_options)
        audited_after["image_options"] = _option_fields(after.image_options)
    await write_audit_log(
        session,
        audit_logs,
        actor_user_id=actor.user_id,
        actor_roles=actor.roles,
        action=action,
        target_type="model",
        target_id=str(after.id),
        before=audited_before,
        after=audited_after,
    )


async def _replace_image_options(
    session: AsyncSession, actor: Actor, model_id: uuid.UUID, rows: tuple[ImageOption, ...]
) -> None:
    """Tablo baştan yazılır. Model satırı çağıran tarafından kilitlenmiştir."""
    await session.execute(
        delete(model_image_options).where(model_image_options.c.model_id == model_id)
    )
    await session.execute(
        insert(model_image_options),
        [
            dataclasses.asdict(row) | {"model_id": model_id, "updated_by": actor.user_id}
            for row in rows
        ],
    )


def _option_fields(rows: tuple[ImageOption, ...]) -> list[dict[str, Any]]:
    return [dataclasses.asdict(row) for row in rows]


def _fields(model: ManagedModel, names: tuple[str, ...]) -> dict[str, Any]:
    return {name: getattr(model, name) for name in names}


def constraint_error(error: IntegrityError) -> Exception:
    """Hangi benzersizlik kuralına takıldı? Başka bir kuralsa hatayı olduğu gibi döner."""
    diagnostic = getattr(error.orig, "diag", None)
    taken = _CONSTRAINTS.get(getattr(diagnostic, "constraint_name", None))
    return error if taken is None else taken()


async def _load_one(session: AsyncSession, model_id: uuid.UUID) -> ManagedModel:
    found = await _load(session, models.c.id == model_id)
    if not found:
        raise ModelNotFoundError
    return found[0]


async def _load(session: AsyncSession, *filters: ColumnElement[bool]) -> list[ManagedModel]:
    rows = (
        await session.execute(
            select(models, average_thinking(), thinking_answers())
            .where(*filters)
            .order_by(models.c.code)
        )
    ).all()
    ids = [row.id for row in rows]
    prices = await _current_prices(session, ids)
    rules = await _rules(session)
    options = await _image_options(session, ids)
    # Model ilk fiyatıyla birlikte yazılır, bu yüzden her modelin başlamış bir fiyatı vardır.
    return [
        _model(row, prices[row.id], tuple(rules[row.id]), tuple(options[row.id])) for row in rows
    ]


async def _current_prices(session: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, Price]:
    """Her modelin başlamış fiyatlarından en yenisi."""
    query = (
        select(model_prices)
        .ext(distinct_on(model_prices.c.model_id))
        .where(model_prices.c.model_id.in_(ids), model_prices.c.valid_from <= func.now())
        .order_by(model_prices.c.model_id, model_prices.c.valid_from.desc())
    )
    return {row.model_id: price_from_row(row) for row in await session.execute(query)}


async def _rules(session: AsyncSession) -> dict[uuid.UUID, list[str]]:
    """Model kimliği ve onu kullanan kuralların görev türleri. Kural sayısı azdır, hepsi okunur."""
    used: dict[uuid.UUID, list[str]] = defaultdict(list)
    for row in await session.execute(select(routing_rules).order_by(routing_rules.c.task_type)):
        used[row.primary_model_id].append(row.task_type)
        if row.fallback_model_id is not None:
            used[row.fallback_model_id].append(row.task_type)
    return used


async def _image_options(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[ImageOption]]:
    """Görsel modellerinin boyut tabloları. Sıra common.yaml'daki değerlerin sırasıdır."""
    found: dict[uuid.UUID, list[ImageOption]] = defaultdict(list)
    query = select(model_image_options).where(model_image_options.c.model_id.in_(ids))
    for row in await session.execute(query):
        found[row.model_id].append(image_option_from_row(row))
    for rows in found.values():
        rows.sort(
            key=lambda option: (ASPECTS.index(option.aspect), QUALITIES.index(option.quality))
        )
    return found


def image_option_from_row(row: Row[Any]) -> ImageOption:
    return ImageOption(
        aspect=row.aspect,
        quality=row.quality,
        width=row.width,
        height=row.height,
        expected_output_tokens=row.expected_output_tokens,
        measured=row.measured,
    )


def price_from_row(row: Row[Any]) -> Price:
    return Price(
        id=row.id,
        model_id=row.model_id,
        amounts=PriceAmounts(
            input_per_mtok=row.input_per_mtok,
            output_per_mtok=row.output_per_mtok,
            cache_read_per_mtok=row.cache_read_per_mtok,
            cache_write_per_mtok=row.cache_write_per_mtok,
            unit=row.unit,
            unit_price=row.unit_price,
            long_above_tokens=row.long_above_tokens,
            long_input_per_mtok=row.long_input_per_mtok,
            long_output_per_mtok=row.long_output_per_mtok,
            long_cache_read_per_mtok=row.long_cache_read_per_mtok,
            long_cache_write_per_mtok=row.long_cache_write_per_mtok,
            web_search_per_call=row.web_search_per_call,
        ),
        valid_from=row.valid_from,
        created_by=row.created_by,
        created_at=row.created_at,
    )


def _model(
    row: Row[Any],
    price: Price,
    used_in_rules: tuple[str, ...],
    image_options: tuple[ImageOption, ...],
) -> ManagedModel:
    return ManagedModel(
        id=row.id,
        code=row.code,
        display_name=row.display_name,
        provider=row.provider,
        gateway=row.gateway,
        gateway_model_name=row.gateway_model_name,
        kind=row.kind,
        capabilities=tuple(row.capabilities),
        context_window=row.context_window,
        max_output_tokens=row.max_output_tokens,
        reasoning_effort=row.reasoning_effort,
        thinking=None
        if row.reasoning_effort in (None, "none")
        else ThinkingAverage(row.average_thinking, row.thinking_answers),
        status=row.status,
        current_price=price,
        used_in_rules=used_in_rules,
        image_options=image_options,
        created_at=row.created_at,
        updated_at=row.updated_at,
        activated_at=row.activated_at,
        deactivated_at=row.deactivated_at,
        closed_with_provider=row.closed_with_provider,
    )
