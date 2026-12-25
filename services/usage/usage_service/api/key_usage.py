"""Anahtar başına harcama ucu (contracts/openapi/usage.yaml)."""

import uuid

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from usage_service.api.date_range import ChosenDays
from usage_service.application.list_key_usage import ListKeyUsage


class KeyUsageBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key_id: uuid.UUID
    total_cost: int


class KeyUsageListBody(BaseModel):
    items: list[KeyUsageBody]


def key_usage_router(list_usage: ListKeyUsage) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/usage", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("/keys", operation_id="adminListKeyUsage")
    async def get_keys(days: ChosenDays) -> KeyUsageListBody:
        found = await list_usage(days)
        return KeyUsageListBody(items=[KeyUsageBody.model_validate(item) for item in found])

    return router
