"""Sistemin anlık durumunu veren uç (contracts/openapi/usage.yaml)."""

import datetime

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from usage_service.application.check_system_health import CheckSystemHealth
from usage_service.domain.system_health import (
    ConsumerName,
    DependencyName,
    HealthStatus,
    ServiceName,
    WorkerName,
)


class _Body(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class _OutboxBody(_Body):
    waiting: int
    held: int
    oldest_delay_seconds: int


class _ServiceBody(_Body):
    name: ServiceName
    status: HealthStatus
    database: HealthStatus
    redis: HealthStatus | None
    publishes_events: bool
    outbox: _OutboxBody | None


class _WorkerBody(_Body):
    name: WorkerName
    status: HealthStatus


class _DependencyBody(_Body):
    name: DependencyName
    status: HealthStatus


class _QueueBody(_Body):
    service: ConsumerName
    status: HealthStatus
    waiting: int | None
    dead_lettered: int | None


class SystemHealthBody(_Body):
    checked_at: datetime.datetime
    services: list[_ServiceBody]
    workers: list[_WorkerBody]
    dependencies: list[_DependencyBody]
    queues: list[_QueueBody]


def system_health_router(check: CheckSystemHealth) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/usage", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("/system-health", operation_id="adminGetSystemHealth")
    async def get_system_health() -> SystemHealthBody:
        return SystemHealthBody.model_validate(await check())

    return router
