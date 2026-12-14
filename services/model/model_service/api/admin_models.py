"""/v1/admin/models uçları, yalnızca admin çağırır. Sözleşmesi contracts/openapi/model.yaml."""

import dataclasses
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any, Literal, Self

from codit_platform.auth import User, current_admin
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)

from model_service.application.manage_models import ManageModels
from model_service.application.try_model import TryError, TryModel
from model_service.domain.managed_model import (
    Actor,
    Gateway,
    GatewayModelTakenError,
    KindMismatchError,
    ManagedModel,
    ModelCodeTakenError,
    ModelNotFoundError,
    NewModel,
    Price,
    PriceAmounts,
    PriceUnit,
    Provider,
)
from model_service.domain.model_change import (
    FieldLockedError,
    InvalidFieldError,
    ModelChanges,
    ModelInUseError,
)
from model_service.domain.selection import ModelKind, ModelStatus

NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Model yok."}}
# Model eklendikten sonra hiç değişmeyen alanlar.
LOCKED = {"code", "provider", "gateway", "kind"}
CONFLICT: dict[int | str, dict[str, Any]] = {409: {"description": "Aynı adla model var."}}
IN_USE: dict[int | str, dict[str, Any]] = {409: {"description": "Model bir kuralda kullanılıyor."}}

# Üst sınırlar sütunların sınırıdır (bigint ve integer). strict: 1.0 ya da "1" sayı sayılmaz.
Amount = Annotated[
    int, Field(strict=True, ge=0, le=2**63 - 1, json_schema_extra={"format": "int64"})
]
TokenLimit = Annotated[int, Field(strict=True, ge=1, le=2**31 - 1)]
# PostgreSQL \x00 karakterini yazıda saklayamaz.
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, pattern=r"^[^\x00]*$")]


def _unique(values: list[str]) -> list[str]:
    if len(set(values)) != len(values):
        raise ValueError("values must be unique")
    return values


DisplayName = Annotated[Name, StringConstraints(max_length=100)]
Capabilities = Annotated[list[Name], AfterValidator(_unique)]


class PriceAmountsBody(BaseModel):
    input_per_mtok: Amount | None
    output_per_mtok: Amount | None
    cache_read_per_mtok: Amount | None
    cache_write_per_mtok: Amount | None
    unit: PriceUnit | None
    unit_price: Amount | None


class PriceBody(PriceAmountsBody):
    id: uuid.UUID
    model_id: uuid.UUID
    valid_from: datetime
    state: Literal["past", "current", "scheduled"]
    created_by: uuid.UUID
    created_at: datetime

    @classmethod
    def of(cls, price: Price, state: Literal["past", "current", "scheduled"]) -> Self:
        return cls(
            **dataclasses.asdict(price.amounts),
            id=price.id,
            model_id=price.model_id,
            valid_from=price.valid_from,
            state=state,
            created_by=price.created_by,
            created_at=price.created_at,
        )


class NewPriceBody(PriceAmountsBody):
    @model_validator(mode="after")
    def _token_or_unit(self) -> Self:
        token = (self.input_per_mtok, self.output_per_mtok)
        cache = (self.cache_read_per_mtok, self.cache_write_per_mtok)
        unit = (self.unit, self.unit_price)
        is_token = None not in token and unit == (None, None)
        is_unit = None not in unit and token == cache == (None, None)
        if not (is_token or is_unit):
            raise ValueError("either token prices or a unit price must be set")
        return self


class NewModelBody(BaseModel):
    """Bir alanın kuralı kendinden önceki alanlara bakabilir, bu yüzden sıra önemlidir."""

    code: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]*$", max_length=64)]
    display_name: DisplayName
    provider: Provider
    kind: ModelKind
    gateway: Gateway
    gateway_model_name: Name
    capabilities: Capabilities
    context_window: TokenLimit | None
    max_output_tokens: TokenLimit | None
    price: NewPriceBody

    @field_validator("gateway")
    @classmethod
    def _gateway_fits(cls, value: Gateway, info: ValidationInfo) -> Gateway:
        if info.data.get("kind") == "text" and value != "litellm":
            raise ValueError("text models go through litellm")
        if info.data.get("provider") == "fal" and value != "fal":
            raise ValueError("fal models go through fal")
        return value

    @field_validator("context_window", "max_output_tokens")
    @classmethod
    def _only_in_text(cls, value: int | None, info: ValidationInfo) -> int | None:
        kind = info.data.get("kind")
        # kind yoksa kendisi geçersizdir, hata zaten o alana yazılır.
        if kind is not None and (kind == "text") != (value is not None):
            raise ValueError("token limits must be set only for text models")
        return value

    @field_validator("max_output_tokens")
    @classmethod
    def _below_context(cls, value: int | None, info: ValidationInfo) -> int | None:
        window = info.data.get("context_window")
        if value is not None and window is not None and value >= window:
            raise ValueError("max_output_tokens must be below context_window")
        return value

    def to_domain(self) -> NewModel:
        return NewModel(
            code=self.code,
            display_name=self.display_name,
            provider=self.provider,
            gateway=self.gateway,
            gateway_model_name=self.gateway_model_name,
            kind=self.kind,
            capabilities=tuple(self.capabilities),
            context_window=self.context_window,
            max_output_tokens=self.max_output_tokens,
            price=PriceAmounts(**self.price.model_dump()),
        )


class UpdateModelBody(BaseModel):
    """Yalnızca gönderilen alanlar değişir. Varsayılan değerler kullanılmaz."""

    # Değişmeyen bir alan gönderilirse bunu görüp hata dönebilmek için fazladan alanlar tutulur.
    model_config = ConfigDict(extra="allow")

    display_name: DisplayName = ""
    capabilities: Capabilities = []
    context_window: TokenLimit | None = None
    max_output_tokens: TokenLimit | None = None
    gateway_model_name: Name = ""

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if not self.model_fields_set & (type(self).model_fields.keys() | LOCKED):
            raise ValueError("at least one field must be sent")
        return self

    def to_domain(self) -> ModelChanges:
        sent = self.model_fields_set
        if sent & LOCKED:
            raise FieldLockedError
        changes = ModelChanges()
        if "display_name" in sent:
            changes["display_name"] = self.display_name
        if "capabilities" in sent:
            changes["capabilities"] = tuple(self.capabilities)
        if "context_window" in sent:
            changes["context_window"] = self.context_window
        if "max_output_tokens" in sent:
            changes["max_output_tokens"] = self.max_output_tokens
        if "gateway_model_name" in sent:
            changes["gateway_model_name"] = self.gateway_model_name
        return changes


class AdminModelBody(BaseModel):
    id: uuid.UUID
    code: str
    display_name: str
    provider: Provider
    gateway: Gateway
    gateway_model_name: str
    kind: ModelKind
    capabilities: list[str]
    context_window: int | None
    max_output_tokens: int | None
    status: ModelStatus
    current_price: PriceBody
    used_in_rules: list[str]
    created_at: datetime
    updated_at: datetime
    activated_at: datetime | None
    deactivated_at: datetime | None

    @classmethod
    def of(cls, model: ManagedModel) -> Self:
        fields = {field.name: getattr(model, field.name) for field in dataclasses.fields(model)}
        return cls.model_validate(
            fields | {"current_price": PriceBody.of(model.current_price, "current")}
        )


class TryResultBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    error: TryError | None
    answer: str | None
    latency_ms: int


class AdminModelListBody(BaseModel):
    items: list[AdminModelBody]


async def _actor(admin: Annotated[User, Depends(current_admin)]) -> Actor:
    return Actor(admin.user_id, admin.roles)


CurrentActor = Annotated[Actor, Depends(_actor)]


def admin_models_router(models: ManageModels, try_model: TryModel) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/models", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("", operation_id="adminListModels")
    async def list_models(
        status: ModelStatus | None = None, kind: ModelKind | None = None
    ) -> AdminModelListBody:
        found = await models.all(status=status, kind=kind)
        return AdminModelListBody(items=[AdminModelBody.of(model) for model in found])

    @router.post("", operation_id="adminCreateModel", status_code=201, responses=CONFLICT)
    async def create_model(actor: CurrentActor, body: NewModelBody) -> AdminModelBody:
        with _problems():
            return AdminModelBody.of(await models.create(actor, body.to_domain()))

    @router.get("/{model_id}", operation_id="adminGetModel", responses=NOT_FOUND)
    async def get_model(model_id: uuid.UUID) -> AdminModelBody:
        with _problems():
            return AdminModelBody.of(await models.one(model_id))

    @router.patch("/{model_id}", operation_id="adminUpdateModel", responses=NOT_FOUND | CONFLICT)
    async def update_model(
        actor: CurrentActor, model_id: uuid.UUID, body: UpdateModelBody
    ) -> AdminModelBody:
        with _problems():
            return AdminModelBody.of(await models.update(actor, model_id, body.to_domain()))

    @router.post("/{model_id}/activate", operation_id="adminActivateModel", responses=NOT_FOUND)
    async def activate_model(actor: CurrentActor, model_id: uuid.UUID) -> AdminModelBody:
        with _problems():
            return AdminModelBody.of(await models.activate(actor, model_id))

    @router.post(
        "/{model_id}/deactivate", operation_id="adminDeactivateModel", responses=NOT_FOUND | IN_USE
    )
    async def deactivate_model(actor: CurrentActor, model_id: uuid.UUID) -> AdminModelBody:
        with _problems():
            return AdminModelBody.of(await models.deactivate(actor, model_id))

    @router.post("/{model_id}/try", operation_id="adminTryModel", responses=NOT_FOUND)
    async def try_one_model(model_id: uuid.UUID) -> TryResultBody:
        with _problems():
            return TryResultBody.model_validate(await try_model(model_id))

    return router


# Hatanın durum kodu ve adı. Ek alan taşıyan hatalar _problems içinde ayrıca yazılır.
_PROBLEMS: dict[type[Exception], tuple[int, str]] = {
    ModelNotFoundError: (404, "not_found"),
    ModelCodeTakenError: (409, "model_code_taken"),
    GatewayModelTakenError: (409, "gateway_model_taken"),
    KindMismatchError: (422, "kind_mismatch"),
    FieldLockedError: (422, "field_locked"),
}


@contextmanager
def _problems() -> Iterator[None]:
    try:
        yield
    except ModelInUseError as error:
        extra = {"used_in_rules": list(error.task_types)}
        raise ProblemError(409, "model_in_use", extra=extra) from None
    except InvalidFieldError as error:
        errors = [{"field": error.field, "code": "invalid"}]
        raise ProblemError(422, "validation_failed", extra={"errors": errors}) from None
    except tuple(_PROBLEMS) as error:
        raise ProblemError(*_PROBLEMS[type(error)]) from None
