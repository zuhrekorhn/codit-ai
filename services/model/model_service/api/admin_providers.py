"""/v1/admin/providers uçları, yalnızca admin çağırır. Sözleşmesi contracts/openapi/model.yaml."""

import uuid
from typing import Self

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from model_service.api.admin_common import CurrentActor, problems
from model_service.application.manage_models import ManageModels
from model_service.domain.managed_model import Provider
from model_service.domain.provider_change import ProviderChange


class ProviderChangeBody(BaseModel):
    changed: list[uuid.UUID]
    skipped: list[uuid.UUID]

    @classmethod
    def of(cls, change: ProviderChange) -> Self:
        return cls(changed=[model.id for model in change.changed], skipped=list(change.skipped))


def admin_providers_router(models: ManageModels) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/providers", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.post("/{provider}/activate", operation_id="adminActivateProvider")
    async def activate_provider(actor: CurrentActor, provider: Provider) -> ProviderChangeBody:
        return ProviderChangeBody.of(await models.open_provider(actor, provider))

    @router.post(
        "/{provider}/deactivate",
        operation_id="adminDeactivateProvider",
        responses={409: {"description": "Sağlayıcının modelleri kurallarda kullanılıyor."}},
    )
    async def deactivate_provider(actor: CurrentActor, provider: Provider) -> ProviderChangeBody:
        with problems():
            return ProviderChangeBody.of(await models.close_provider(actor, provider))

    return router
