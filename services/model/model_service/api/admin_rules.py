"""/v1/admin/routing-rules uçları. Sözleşmesi contracts/openapi/model.yaml."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict

from model_service.api.admin_common import CurrentActor, problems
from model_service.application.manage_rules import ManageRules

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
