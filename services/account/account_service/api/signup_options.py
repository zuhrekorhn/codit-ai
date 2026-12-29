"""Sitenin giriş yapmamış ziyaretçiye ne göstereceğini söyleyen herkese açık uç.

Sözleşmesi contracts/openapi/account.yaml.
"""

from fastapi import APIRouter
from pydantic import BaseModel

from account_service.ports.trial_settings import TrialSettingsReader


class SignupOptionsBody(BaseModel):
    is_guest_chat_open: bool


def signup_options_router(trial_settings: TrialSettingsReader) -> APIRouter:
    router = APIRouter(tags=["trial"])

    @router.get("/v1/signup-options", operation_id="getSignupOptions")
    async def read() -> SignupOptionsBody:
        """Günlük sınırlar bilerek yok, kötüye kullanmak isteyene yol gösterirdi."""
        return SignupOptionsBody(is_guest_chat_open=(await trial_settings.read()).is_open)

    return router
