"""Sitenin giriş yapmamış ziyaretçiye ne göstereceğini söyleyen herkese açık uç.

Sözleşmesi contracts/openapi/account.yaml.
"""

from fastapi import APIRouter
from pydantic import BaseModel

from account_service.domain.signup import OpenTo
from account_service.ports.signup_settings import SignupRuleReader
from account_service.ports.trial_settings import TrialSettingsReader


class SignupOptionsBody(BaseModel):
    is_guest_chat_open: bool
    signup_open_to: OpenTo
    signup_domains: list[str]


def signup_options_router(
    trial_settings: TrialSettingsReader, signup_rules: SignupRuleReader
) -> APIRouter:
    router = APIRouter(tags=["trial"])

    @router.get("/v1/signup-options", operation_id="getSignupOptions")
    async def read() -> SignupOptionsBody:
        """Günlük sınırlar bilerek yok, kötüye kullanmak isteyene yol gösterirdi."""
        rule = await signup_rules.read()
        return SignupOptionsBody(
            is_guest_chat_open=(await trial_settings.read()).is_open,
            signup_open_to=rule.open_to,
            # Herkese açıkken saklanan liste dışarıya söylenmez.
            signup_domains=list(rule.domains) if rule.open_to is OpenTo.DOMAINS else [],
        )

    return router
