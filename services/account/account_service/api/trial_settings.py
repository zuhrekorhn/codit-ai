"""Misafir ayarının yönetici uçları. Sözleşmesi contracts/openapi/account.yaml."""

from typing import Annotated, Self

from codit_platform.auth import User, current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from account_service.domain.block import Actor
from account_service.domain.trial import TrialLimits, TrialSettings
from account_service.ports.trial_settings import TrialSettingsStore


class TrialSettingsBody(BaseModel):
    # strict: 1.0 ya da "1" sayı sayılmaz. Sınırlar tablodaki kurallarla aynı.
    is_open: Annotated[bool, Field(strict=True)]
    messages_per_device: Annotated[int, Field(strict=True, ge=1, le=20)]
    messages_per_ip: Annotated[int, Field(strict=True, ge=1, le=500)]
    daily_cap: Annotated[int, Field(strict=True, ge=1, le=5000)]

    @classmethod
    def of(cls, settings: TrialSettings) -> Self:
        return cls(
            is_open=settings.is_open,
            messages_per_device=settings.limits.per_device,
            messages_per_ip=settings.limits.per_ip,
            daily_cap=settings.limits.total,
        )


def trial_settings_router(store: TrialSettingsStore) -> APIRouter:
    router = APIRouter(prefix="/v1/admin/account", tags=["admin"])
    Admin = Annotated[User, Depends(current_admin)]  # noqa: N806 (tür takma adı)

    @router.get("/trial-settings", operation_id="adminGetTrialSettings")
    async def read(_: Admin) -> TrialSettingsBody:
        return TrialSettingsBody.of(await store.read())

    @router.put("/trial-settings", operation_id="adminSetTrialSettings")
    async def change(admin: Admin, body: TrialSettingsBody) -> TrialSettingsBody:
        limits = TrialLimits(body.messages_per_device, body.messages_per_ip, body.daily_cap)
        settings = TrialSettings(body.is_open, limits)
        await store.change(Actor(admin.user_id, admin.roles), settings)
        return TrialSettingsBody.of(settings)

    return router
