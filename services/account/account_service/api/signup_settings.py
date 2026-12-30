"""Üyelik kuralının yönetici uçları. Sözleşmesi contracts/openapi/account.yaml."""

from typing import Annotated, Self

from codit_platform.auth import User, current_admin
from fastapi import APIRouter, Depends
from pydantic import AfterValidator, BaseModel, Field, model_validator

from account_service.domain.block import Actor
from account_service.domain.signup import MAX_DOMAINS, OpenTo, SignupRule, normalize_domain
from account_service.ports.signup_settings import SignupRuleStore


def _domain(text: str) -> str:
    domain = normalize_domain(text)
    if domain is None:
        raise ValueError("not_a_domain")
    return domain


class SignupSettingsBody(BaseModel):
    open_to: OpenTo
    domains: Annotated[
        list[Annotated[str, Field(max_length=253), AfterValidator(_domain)]],
        Field(max_length=MAX_DOMAINS),
    ]

    @model_validator(mode="after")
    def _needs_a_domain(self) -> Self:
        if self.open_to is OpenTo.DOMAINS and not self.domains:
            raise ValueError("domains_required")
        return self

    @classmethod
    def of(cls, rule: SignupRule) -> Self:
        return cls(open_to=rule.open_to, domains=list(rule.domains))


def signup_settings_router(store: SignupRuleStore) -> APIRouter:
    router = APIRouter(prefix="/v1/admin/account", tags=["admin"])
    Admin = Annotated[User, Depends(current_admin)]  # noqa: N806 (tür takma adı)

    @router.get("/signup-settings", operation_id="adminGetSignupSettings")
    async def read(_: Admin) -> SignupSettingsBody:
        return SignupSettingsBody.of(await store.read())

    @router.put("/signup-settings", operation_id="adminSetSignupSettings")
    async def change(admin: Admin, body: SignupSettingsBody) -> SignupSettingsBody:
        rule = SignupRule(body.open_to, tuple(sorted(set(body.domains))))
        await store.change(Actor(admin.user_id, admin.roles), rule)
        return SignupSettingsBody.of(rule)

    return router
