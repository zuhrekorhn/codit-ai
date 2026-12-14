"""/v1/me/consents uçları: onayları okur ve kaydeder. Sözleşmesi contracts/openapi/account.yaml'da.

Bu uçlar onay istemez. Onay vermemiş kullanıcı onayını ancak buradan verebilir.
"""

from collections.abc import Iterable
from datetime import datetime
from typing import Annotated

from codit_platform.auth import Identity, current_identity
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from account_service.api.current_profile import profile_of_caller, token_claims
from account_service.application.consents import ListConsents, RecordConsents
from account_service.application.get_profile import GetProfile
from account_service.domain.consent import (
    ConsentDecision,
    ConsentState,
    ConsentType,
    InvalidConsentListError,
    OutdatedDocumentVersionError,
    RequiredConsentCannotBeRevokedError,
)
from account_service.domain.profile import Profile


class ConsentDecisionBody(BaseModel):
    consent_type: ConsentType
    document_version: str
    granted: bool


class RecordConsentsBody(BaseModel):
    consents: list[ConsentDecisionBody] = Field(min_length=1, max_length=5)


class ConsentStateBody(BaseModel):
    consent_type: ConsentType
    required: bool
    current_version: str
    document_version: str | None
    granted: bool
    updated_at: datetime | None


class ConsentList(BaseModel):
    items: list[ConsentStateBody]


def _body(states: Iterable[ConsentState]) -> ConsentList:
    return ConsentList(
        items=[
            ConsentStateBody(
                consent_type=state.document.consent_type,
                required=state.required,
                current_version=state.document.version,
                document_version=state.latest.decision.document_version if state.latest else None,
                granted=state.latest is not None and state.latest.decision.granted,
                updated_at=state.latest.decided_at if state.latest else None,
            )
            for state in states
        ]
    )


def consents_router(
    get_profile: GetProfile, list_consents: ListConsents, record_consents: RecordConsents
) -> APIRouter:
    router = APIRouter(prefix="/v1/me/consents", tags=["consents"])
    Caller = Annotated[Profile, Depends(profile_of_caller(get_profile))]  # noqa: N806 (takma ad)
    SignedIn = Annotated[Identity, Depends(current_identity)]  # noqa: N806

    @router.get("", operation_id="listConsents")
    async def list_all(caller: Caller) -> ConsentList:
        return _body(await list_consents(caller.user_id))

    @router.post("", operation_id="recordConsents", status_code=status.HTTP_201_CREATED)
    async def record(person: SignedIn, caller: Caller, body: RecordConsentsBody) -> ConsentList:
        decisions = [
            ConsentDecision(c.consent_type, c.document_version, c.granted) for c in body.consents
        ]
        try:
            states = await record_consents(
                person.subject, caller.ids, decisions, token_claims(person)
            )
            return _body(states)
        except OutdatedDocumentVersionError:
            raise ProblemError(422, "outdated_document_version") from None
        except RequiredConsentCannotBeRevokedError:
            raise ProblemError(422, "required_consent_cannot_be_revoked") from None
        except InvalidConsentListError as error:
            field = f"consents[{error.index}].consent_type"
            raise ProblemError(
                422, "validation_failed", extra={"errors": [{"field": field, "code": "invalid"}]}
            ) from None

    return router
