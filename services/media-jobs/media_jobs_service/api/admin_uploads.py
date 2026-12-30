"""Saatlik yükleme sınırının yönetici uçları. Sözleşmesi contracts/openapi/media-jobs.yaml."""

from typing import Annotated

from codit_platform.auth import User, current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from media_jobs_service.domain.upload_settings import SettingsEditor, UploadSettings
from media_jobs_service.ports.upload_settings import UploadSettingsStore


class UploadSettingsBody(BaseModel):
    # strict: 1.0 ya da "1" sayı sayılmaz. Aralık tablodaki kuralla aynı.
    images_per_hour: Annotated[int, Field(strict=True, ge=5, le=300)]


def admin_uploads_router(store: UploadSettingsStore) -> APIRouter:
    router = APIRouter(prefix="/v1/admin/media-jobs", tags=["admin"])
    Admin = Annotated[User, Depends(current_admin)]  # noqa: N806 (tür takma adı)

    @router.get("/upload-settings", operation_id="adminGetUploadSettings")
    async def read(_: Admin) -> UploadSettingsBody:
        return UploadSettingsBody(images_per_hour=(await store.read()).images_per_hour)

    @router.put("/upload-settings", operation_id="adminSetUploadSettings")
    async def change(admin: Admin, body: UploadSettingsBody) -> UploadSettingsBody:
        editor = SettingsEditor(admin.user_id, admin.roles)
        await store.change(editor, UploadSettings(body.images_per_hour))
        return body

    return router
