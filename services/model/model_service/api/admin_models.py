"""/v1/admin/models uçları, yalnızca admin çağırır. Sözleşmesi contracts/openapi/model.yaml."""

import dataclasses
import uuid
from datetime import datetime
from typing import Annotated, Any, Self

from codit_platform.auth import current_admin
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

from model_service.api.admin_common import NOT_FOUND, CurrentActor, problems
from model_service.api.admin_prices import NewPriceBody, PriceBody
from model_service.application.manage_models import ManageModels
from model_service.application.try_model import TryModel
from model_service.domain.generated_image import ImageContentType
from model_service.domain.image_options import (
    ASPECTS,
    QUALITIES,
    ImageAspect,
    ImageOption,
    ImageQuality,
)
from model_service.domain.managed_model import (
    Gateway,
    ManagedModel,
    NewModel,
    PriceAmounts,
    Provider,
)
from model_service.domain.model_change import (
    FieldLockedError,
    ModelChanges,
)
from model_service.domain.model_try import TryError
from model_service.domain.selection import ModelKind, ModelStatus, ReasoningEffort

# Model eklendikten sonra hiç değişmeyen alanlar.
LOCKED = {"code", "provider", "gateway", "kind"}
CONFLICT: dict[int | str, dict[str, Any]] = {409: {"description": "Aynı adla model var."}}
IN_USE: dict[int | str, dict[str, Any]] = {409: {"description": "Model bir kuralda kullanılıyor."}}

# Üst sınır sütunun sınırıdır (integer). strict: 1.0 ya da "1" sayı sayılmaz.
TokenLimit = Annotated[int, Field(strict=True, ge=1, le=2**31 - 1)]
# PostgreSQL \x00 karakterini yazıda saklayamaz.
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, pattern=r"^[^\x00]*$")]


def _unique(values: list[str]) -> list[str]:
    if len(set(values)) != len(values):
        raise ValueError("values must be unique")
    return values


DisplayName = Annotated[Name, StringConstraints(max_length=100)]
Capabilities = Annotated[list[Name], AfterValidator(_unique)]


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
    reasoning_effort: ReasoningEffort | None = None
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

    @field_validator("reasoning_effort")
    @classmethod
    def _thinks_only_in_text(
        cls, value: ReasoningEffort | None, info: ValidationInfo
    ) -> ReasoningEffort | None:
        if value is not None and info.data.get("kind", "text") != "text":
            raise ValueError("reasoning_effort can be set only for text models")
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
            reasoning_effort=self.reasoning_effort,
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
    reasoning_effort: ReasoningEffort | None = None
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
        if "reasoning_effort" in sent:
            changes["reasoning_effort"] = self.reasoning_effort
        if "gateway_model_name" in sent:
            changes["gateway_model_name"] = self.gateway_model_name
        return changes


# Sağlayıcıların bugün verdiği en büyük kenarın birkaç katı. Yanlış yazılmış sayıyı yakalar.
MAX_SIDE = 8192


class ImageOptionBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    aspect: ImageAspect
    quality: ImageQuality
    width: int = Field(ge=1, le=MAX_SIDE)
    height: int = Field(ge=1, le=MAX_SIDE)
    expected_output_tokens: int | None = Field(ge=1, le=2**31 - 1)
    measured: bool

    @model_validator(mode="after")
    def _fits_aspect(self) -> Self:
        fits = {
            "square": self.width == self.height,
            "landscape": self.width > self.height,
            "portrait": self.width < self.height,
            "wide": self.width >= self.height * 2,
            "tall": self.height >= self.width * 2,
        }
        if not fits[self.aspect]:
            raise ValueError("width and height must fit the aspect")
        return self

    def to_domain(self) -> ImageOption:
        return ImageOption(**self.model_dump())


class ImageOptionsBody(BaseModel):
    image_options: list[ImageOptionBody] = Field(max_length=len(ASPECTS) * len(QUALITIES))


class ThinkingAverageBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    average_tokens: int | None
    answer_count: int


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
    reasoning_effort: ReasoningEffort | None
    thinking: ThinkingAverageBody | None
    status: ModelStatus
    current_price: PriceBody
    used_in_rules: list[str]
    image_options: list[ImageOptionBody]
    created_at: datetime
    updated_at: datetime
    activated_at: datetime | None
    deactivated_at: datetime | None
    closed_with_provider: bool

    @classmethod
    def of(cls, model: ManagedModel) -> Self:
        fields = {field.name: getattr(model, field.name) for field in dataclasses.fields(model)}
        return cls.model_validate(
            fields | {"current_price": PriceBody.of(model.current_price, "current")}
        )


class TryOptionsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    aspect: ImageAspect
    quality: ImageQuality


class TryBody(BaseModel):
    """Alan hiç gönderilmezse katalogdaki ayar denenir, null gönderilirse ayarsız denenir.

    options yalnızca görsel modelinde gönderilir.
    """

    reasoning_effort: ReasoningEffort | None = None
    options: TryOptionsBody | None = None


# İstek gövdesiz gelirse kullanılır. Hiçbir alanı gönderilmemiş sayılır.
EMPTY_TRY = TryBody()


class TryUsageBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    input_tokens: int
    output_tokens: int
    reasoning_tokens: int | None
    counted_by_gateway: bool
    estimated_from_catalog: bool
    web_search_calls: int


class TryImageBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    content_type: ImageContentType
    data_base64: str
    width: int
    height: int


class TryResultBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    error: TryError | None
    answer: str | None
    latency_ms: int
    usage: TryUsageBody | None
    cost: int | None
    image: TryImageBody | None


class AdminModelListBody(BaseModel):
    items: list[AdminModelBody]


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
        with problems():
            return AdminModelBody.of(await models.create(actor, body.to_domain()))

    @router.get("/{model_id}", operation_id="adminGetModel", responses=NOT_FOUND)
    async def get_model(model_id: uuid.UUID) -> AdminModelBody:
        with problems():
            return AdminModelBody.of(await models.one(model_id))

    @router.patch("/{model_id}", operation_id="adminUpdateModel", responses=NOT_FOUND | CONFLICT)
    async def update_model(
        actor: CurrentActor, model_id: uuid.UUID, body: UpdateModelBody
    ) -> AdminModelBody:
        with problems():
            return AdminModelBody.of(await models.update(actor, model_id, body.to_domain()))

    @router.put(
        "/{model_id}/image-options", operation_id="adminPutImageOptions", responses=NOT_FOUND
    )
    async def put_image_options(
        actor: CurrentActor, model_id: uuid.UUID, body: ImageOptionsBody
    ) -> AdminModelBody:
        rows = [row.to_domain() for row in body.image_options]
        with problems():
            return AdminModelBody.of(await models.set_image_options(actor, model_id, rows))

    @router.post("/{model_id}/activate", operation_id="adminActivateModel", responses=NOT_FOUND)
    async def activate_model(actor: CurrentActor, model_id: uuid.UUID) -> AdminModelBody:
        with problems():
            return AdminModelBody.of(await models.activate(actor, model_id))

    @router.post(
        "/{model_id}/deactivate", operation_id="adminDeactivateModel", responses=NOT_FOUND | IN_USE
    )
    async def deactivate_model(actor: CurrentActor, model_id: uuid.UUID) -> AdminModelBody:
        with problems():
            return AdminModelBody.of(await models.deactivate(actor, model_id))

    @router.post("/{model_id}/try", operation_id="adminTryModel", responses=NOT_FOUND)
    async def try_one_model(model_id: uuid.UUID, body: TryBody = EMPTY_TRY) -> TryResultBody:
        effort = body.reasoning_effort if "reasoning_effort" in body.model_fields_set else "saved"
        options = None if body.options is None else (body.options.aspect, body.options.quality)
        with problems():
            return TryResultBody.model_validate(await try_model(model_id, effort, options))

    return router
