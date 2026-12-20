"""Panelin mesaj sınırını okuduğu uç. Sözleşmesi contracts/openapi/chat.yaml."""

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel


class ChatLimitsBody(BaseModel):
    answers_per_minute: int


def limits_router(answers_per_minute: int) -> APIRouter:
    """Değer servisin ayarından gelir, panelden değişmez."""
    router = APIRouter(tags=["admin"], dependencies=[Depends(current_admin)])

    @router.get("/v1/admin/chat/limits", operation_id="adminGetChatLimits")
    async def read() -> ChatLimitsBody:
        return ChatLimitsBody(answers_per_minute=answers_per_minute)

    return router
