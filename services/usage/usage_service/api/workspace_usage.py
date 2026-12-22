"""Kullanıcıya göre kullanım ucu (contracts/openapi/usage.yaml)."""

import uuid

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from usage_service.api.date_range import ChosenDays
from usage_service.api.model_filter import ExcludedModels
from usage_service.application.list_workspace_usage import ListWorkspaceUsage


class _CountsBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    request_count: int
    failed_count: int
    total_cost: int


class _MemberBody(_CountsBody):
    workspace_id: uuid.UUID


class _OthersBody(_CountsBody):
    member_count: int


class WorkspaceUsageBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    members: list[_MemberBody]
    other_members: _OthersBody
    trial: _CountsBody
    deleted: _CountsBody


def workspace_usage_router(list_usage: ListWorkspaceUsage) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/usage", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("/workspaces", operation_id="adminListWorkspaceUsage")
    async def get_workspaces(
        days: ChosenDays,
        without: ExcludedModels = [],  # noqa: B006
    ) -> WorkspaceUsageBody:
        return WorkspaceUsageBody.model_validate(await list_usage(days, without=without))

    return router
