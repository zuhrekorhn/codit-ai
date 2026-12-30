"""/v1/me uçları: profili açar, okur, hesabı siler. Sözleşmesi contracts/openapi/account.yaml'da."""

import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import Annotated

from codit_platform.auth import Identity, current_identity, current_user
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Header, Response, status
from pydantic import BaseModel

from account_service.api.current_profile import profile_of_caller, token_claims
from account_service.application.consents import ListConsents
from account_service.application.delete_account import DeleteAccount
from account_service.application.get_profile import GetProfile
from account_service.application.open_profile import OpenProfile
from account_service.domain.consent import ConsentState, ConsentType
from account_service.domain.current_admin import LastAdminError
from account_service.domain.deletion import ReauthenticationRequiredError
from account_service.domain.profile import (
    AccountDeletedError,
    Profile,
    WorkspaceKind,
    WorkspaceRole,
)
from account_service.domain.signup import SignupNotAllowedError


class MeUser(BaseModel):
    id: uuid.UUID
    display_name: str
    created_at: datetime


class MeWorkspace(BaseModel):
    id: uuid.UUID
    name: str
    kind: WorkspaceKind
    role: WorkspaceRole


class Me(BaseModel):
    user: MeUser
    workspaces: list[MeWorkspace]
    consents_required: list[ConsentType]


class CreateProfileResult(Me):
    claimed_trial_session_id: uuid.UUID | None


def _body(profile: Profile, consents: Iterable[ConsentState]) -> Me:
    return Me(
        user=MeUser(
            id=profile.user_id, display_name=profile.display_name, created_at=profile.created_at
        ),
        workspaces=[
            MeWorkspace(id=m.workspace_id, name=m.name, kind=m.kind, role=m.role)
            for m in profile.memberships
        ],
        consents_required=[state.document.consent_type for state in consents if state.missing],
    )


def me_router(
    open_profile: OpenProfile,
    get_profile: GetProfile,
    list_consents: ListConsents,
    delete_account: DeleteAccount,
) -> APIRouter:
    router = APIRouter(prefix="/v1/me", tags=["me"])
    SignedIn = Annotated[Identity, Depends(current_identity)]  # noqa: N806 (tür takma adı)
    Caller = Annotated[Profile, Depends(profile_of_caller(get_profile))]  # noqa: N806

    @router.post(
        "",
        operation_id="createProfile",
        status_code=status.HTTP_201_CREATED,
        responses={200: {"model": CreateProfileResult}},
    )
    async def create_profile(
        person: SignedIn,
        response: Response,
        x_trial_token: Annotated[str | None, Header()] = None,
    ) -> CreateProfileResult:
        try:
            opened = await open_profile(
                person.subject,
                person.name,
                token_claims(person),
                trial_token=x_trial_token,
                is_admin="admin" in person.roles,
            )
        except AccountDeletedError:
            raise ProblemError(409, "account_deleted") from None
        except SignupNotAllowedError:
            raise ProblemError(403, "signup_not_allowed") from None
        if not opened.created:
            response.status_code = status.HTTP_200_OK
        me = _body(opened.profile, opened.consents)
        return CreateProfileResult(
            **me.model_dump(), claimed_trial_session_id=opened.trial_session_id
        )

    @router.get("", operation_id="getMe")
    async def get_me(caller: Caller) -> Me:
        return _body(caller, await list_consents(caller.user_id))

    # Caller kullanılmaz: silinmiş hesap burada 409 değil, ilk istekteki gibi 202 alır.
    @router.delete(
        "",
        operation_id="deleteMe",
        status_code=status.HTTP_202_ACCEPTED,
        response_class=Response,
        dependencies=[Depends(current_user)],
    )
    async def delete_me(person: SignedIn) -> Response:
        try:
            found = await delete_account(person.subject, person.authenticated_at)
        except ReauthenticationRequiredError:
            raise ProblemError(401, "reauth_required") from None
        except LastAdminError:
            raise ProblemError(409, "last_admin") from None
        if not found:
            raise ProblemError(401, "profile_required")
        return Response(status_code=status.HTTP_202_ACCEPTED)

    return router
