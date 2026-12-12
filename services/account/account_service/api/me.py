"""/v1/me uçları: profili açar ve okur. Sözleşmesi contracts/openapi/account.yaml'da."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from codit_platform.auth import Identity, current_identity, current_user
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel

from account_service.application.get_profile import GetProfile
from account_service.application.open_profile import OpenProfile
from account_service.domain.profile import (
    AccountDeletedError,
    AssignedIds,
    Profile,
    WorkspaceKind,
    WorkspaceRole,
)

ConsentType = Literal[
    "terms", "privacy_notice", "product_improvement", "cross_border_transfer", "marketing"
]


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


def _body(profile: Profile) -> Me:
    return Me(
        user=MeUser(
            id=profile.user_id, display_name=profile.display_name, created_at=profile.created_at
        ),
        workspaces=[
            MeWorkspace(id=m.workspace_id, name=m.name, kind=m.kind, role=m.role)
            for m in profile.memberships
        ],
        # Onaylar Faz 3'ün C diliminde geliyor. O zamana kadar hiçbir onay istenmez.
        consents_required=[],
    )


def _token_ids(person: Identity) -> AssignedIds | None:
    if person.user_id is None:
        return None
    return AssignedIds(person.user_id, person.workspace_ids)


def me_router(open_profile: OpenProfile, get_profile: GetProfile) -> APIRouter:
    router = APIRouter(prefix="/v1/me", tags=["me"])
    SignedIn = Annotated[Identity, Depends(current_identity)]  # noqa: N806 (tür takma adı)

    @router.post(
        "",
        operation_id="createProfile",
        status_code=status.HTTP_201_CREATED,
        responses={200: {"model": CreateProfileResult}},
    )
    async def create_profile(person: SignedIn, response: Response) -> CreateProfileResult:
        try:
            opened = await open_profile(person.subject, person.name, _token_ids(person))
        except AccountDeletedError:
            raise ProblemError(409, "account_deleted") from None
        if not opened.created:
            response.status_code = status.HTTP_200_OK
        # Misafir oturumu Faz 5'te geliyor. O zamana kadar bağlanan oturum yoktur.
        return CreateProfileResult(
            **_body(opened.profile).model_dump(), claimed_trial_session_id=None
        )

    # current_user: uid'si olmayan token'ı 401 profile_required ile geri çevirir. Profil yine de
    # Keycloak kimliğiyle aranır, çünkü account'ta kişinin asıl anahtarı odur (SCHEMA.md).
    @router.get("", operation_id="getMe", dependencies=[Depends(current_user)])
    async def get_me(person: SignedIn) -> Me:
        try:
            profile = await get_profile(person.subject)
        except AccountDeletedError:
            raise ProblemError(409, "account_deleted") from None
        if profile is None:
            raise ProblemError(401, "profile_required")
        return _body(profile)

    return router
