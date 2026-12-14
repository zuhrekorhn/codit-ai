"""/v1/admin/routing-rules uçları. Sözleşmesi contracts/openapi/model.yaml."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends, Path, Response
from pydantic import BaseModel, ConfigDict, ValidationInfo, field_validator

from model_service.api.admin_common import CurrentActor, problems
from model_service.application.manage_rules import ManageRules
from model_service.domain.managed_rule import RuleModels

NO_RULE: dict[int | str, dict[str, Any]] = {404: {"description": "Kural yok."}}
REQUIRED: dict[int | str, dict[str, Any]] = {
    409: {"description": "default ve trial kuralları silinemez."}
}

TaskType = Annotated[str, Path(pattern=r"^[a-z][a-z0-9_]*$", max_length=64)]


class RoutingRuleBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    task_type: str
    primary_model_id: uuid.UUID
    fallback_model_id: uuid.UUID | None
    updated_by: uuid.UUID
    updated_at: datetime


class PutRuleBody(BaseModel):
    primary_model_id: uuid.UUID
    # Zorunludur, yedek yoksa açıkça null yazılır.
    fallback_model_id: uuid.UUID | None

    @field_validator("fallback_model_id")
    @classmethod
    def _differs(cls, value: uuid.UUID | None, info: ValidationInfo) -> uuid.UUID | None:
        if value is not None and value == info.data.get("primary_model_id"):
            raise ValueError("fallback must differ from primary")
        return value


CREATED: dict[int | str, dict[str, Any]] = {
    201: {"description": "Kural açıldı.", "model": RoutingRuleBody}
}


class RoutingRuleListBody(BaseModel):
    items: list[RoutingRuleBody]


def admin_rules_router(rules: ManageRules) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/routing-rules", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("", operation_id="adminListRoutingRules")
    async def list_rules() -> RoutingRuleListBody:
        found = await rules.all()
        return RoutingRuleListBody(items=[RoutingRuleBody.model_validate(rule) for rule in found])

    @router.put("/{task_type}", operation_id="adminPutRoutingRule", responses=CREATED)
    async def put_rule(
        actor: CurrentActor, task_type: TaskType, body: PutRuleBody, response: Response
    ) -> RoutingRuleBody:
        wanted = RuleModels(body.primary_model_id, body.fallback_model_id)
        with problems():
            rule, created = await rules.put(actor, task_type, wanted)
        if created:
            response.status_code = 201
        return RoutingRuleBody.model_validate(rule)

    @router.delete(
        "/{task_type}",
        operation_id="adminDeleteRoutingRule",
        status_code=204,
        responses=NO_RULE | REQUIRED,
    )
    async def delete_rule(actor: CurrentActor, task_type: TaskType) -> None:
        with problems():
            await rules.delete(actor, task_type)

    return router
