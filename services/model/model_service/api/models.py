"""/v1/models uçları, giriş yapmış kullanıcı çağırır. Sözleşmesi contracts/openapi/model.yaml."""

import uuid

from codit_platform.auth import current_user
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from model_service.application.browse_models import BrowseModels
from model_service.domain.managed_model import ModelNotFoundError, Provider
from model_service.domain.selection import ModelKind


class ModelSummaryBody(BaseModel):
    """Modelin kullanıcıya gösterilen alanları. Fiyat ve geçit adı gibi alanlar burada yoktur."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    display_name: str
    provider: Provider
    kind: ModelKind
    capabilities: list[str]
    context_window: int | None
    can_see_images: bool


class ModelListBody(BaseModel):
    items: list[ModelSummaryBody]


def models_router(models: BrowseModels) -> APIRouter:
    router = APIRouter(prefix="/v1/models", tags=["models"], dependencies=[Depends(current_user)])

    @router.get("", operation_id="listModels")
    async def list_models() -> ModelListBody:
        found = await models.selectable()
        return ModelListBody(items=[ModelSummaryBody.model_validate(model) for model in found])

    @router.get(
        "/{model_id}", operation_id="getModel", responses={404: {"description": "Model yok."}}
    )
    async def get_model(model_id: uuid.UUID) -> ModelSummaryBody:
        try:
            return ModelSummaryBody.model_validate(await models.once_active(model_id))
        except ModelNotFoundError:
            raise ProblemError(404, "not_found") from None

    return router
