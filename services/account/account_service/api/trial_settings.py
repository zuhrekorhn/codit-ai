"""Panelin misafir sınırlarını okuduğu uç. Sözleşmesi contracts/openapi/account.yaml."""

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from account_service.domain.trial import TrialLimits


class TrialSettingsBody(BaseModel):
    is_open: bool
    messages_per_device: int
    messages_per_ip: int
    daily_cap: int


def trial_settings_router(limits: TrialLimits, *, is_open: bool) -> APIRouter:
    """Değerler servisin ayarından gelir, panelden değişmez."""
    router = APIRouter(tags=["admin"], dependencies=[Depends(current_admin)])

    @router.get("/v1/admin/account/trial-settings", operation_id="adminGetTrialSettings")
    async def read() -> TrialSettingsBody:
        return TrialSettingsBody(
            is_open=is_open,
            messages_per_device=limits.per_device,
            messages_per_ip=limits.per_ip,
            daily_cap=limits.total,
        )

    return router
