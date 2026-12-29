"""Panelin mesaj sınırlarını okuduğu ve değiştirdiği uçlar (contracts/openapi/chat.yaml)."""

from typing import Annotated

from codit_platform.auth import User, current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from chat_service.domain.guest_settings import GuestSettings, SettingsEditor
from chat_service.ports.guest_settings import GuestSettingsStore

# strict: 1.0 ya da "1" sayı sayılmaz. Aralık tablodaki kuralla aynı.
GuestMaxCharacters = Annotated[int, Field(strict=True, ge=500, le=10_000)]


class ChatLimitsRequest(BaseModel):
    guest_max_characters: GuestMaxCharacters


class ChatLimitsBody(BaseModel):
    answers_per_minute: int
    guest_max_characters: GuestMaxCharacters


def limits_router(answers_per_minute: int, guests: GuestSettingsStore) -> APIRouter:
    """answers_per_minute servisin ayarından gelir, panelden değişmez."""
    router = APIRouter(prefix="/v1/admin/chat", tags=["admin"])
    Admin = Annotated[User, Depends(current_admin)]  # noqa: N806 (tür takma adı)

    def body_of(settings: GuestSettings) -> ChatLimitsBody:
        return ChatLimitsBody(
            answers_per_minute=answers_per_minute, guest_max_characters=settings.max_characters
        )

    @router.get("/limits", operation_id="adminGetChatLimits")
    async def read(_: Admin) -> ChatLimitsBody:
        return body_of(await guests.read())

    @router.put("/limits", operation_id="adminSetChatLimits")
    async def change(admin: Admin, body: ChatLimitsRequest) -> ChatLimitsBody:
        settings = GuestSettings(body.guest_max_characters)
        await guests.change(SettingsEditor(admin.user_id, admin.roles), settings)
        return body_of(settings)

    return router
