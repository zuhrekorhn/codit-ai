"""Ücretsiz denemenin uçları. Sözleşmesi contracts/openapi/account.yaml'da."""

import ipaddress
import uuid
from datetime import datetime
from typing import Any

from codit_platform.auth import calling_service
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field

from account_service.application.open_trial import OpenTrial
from account_service.application.use_trial import UseTrialMessage
from account_service.domain.trial import (
    BotCheckFailedError,
    MessageIdConflictError,
    TrialClosedError,
    TrialExhaustedError,
    TrialMessage,
    TrialSessionClaimedError,
    TrialSessionNotFoundError,
)
from account_service.ports.trials import TrialSessions


class OpenTrialBody(BaseModel):
    # Cloudflare'in yazdığı en uzun cevap 2048 karakter.
    turnstile_token: str = Field(min_length=1, max_length=2048)
    device_id: uuid.UUID


class TrialSessionBody(BaseModel):
    trial_session_id: uuid.UUID
    trial_token: str
    expires_at: datetime
    messages_remaining: int


class ConsumeBody(BaseModel):
    message_id: uuid.UUID
    retry_of: uuid.UUID | None = None


class ConsumeResult(BaseModel):
    messages_remaining: int


class TrialSessionOwner(BaseModel):
    trial_session_id: uuid.UUID
    user_id: uuid.UUID | None
    claimed_at: datetime | None


# Senaryonun hataları ve sözleşmedeki karşılıkları.
_PROBLEMS: dict[type[Exception], tuple[int, str]] = {
    # 503 değil: chat onu arıza sayar, yeniden dener ve account'a giden bütün çağrıları durdurur.
    TrialClosedError: (403, "trial_closed"),
    TrialSessionNotFoundError: (404, "not_found"),
    TrialSessionClaimedError: (409, "trial_session_claimed"),
    MessageIdConflictError: (409, "message_id_conflict"),
    TrialExhaustedError: (429, "trial_exhausted"),
}


class TrialTokenKeys(BaseModel):
    keys: list[dict[str, Any]]


def visitor_ip(request: Request) -> str:
    """X-Forwarded-For'un en sağındaki adresi Traefik yazar, o Traefik'e bağlananın adresidir.

    Onun solundakini arayüzün sunucusu yazmışsa ziyaretçinin adresi odur. Başkasının yazdığı
    başlığı Traefik siler, o zaman tek adres kalır (infra/traefik/traefik.yml).
    """
    addresses = request.headers.get("x-forwarded-for", "").split(",")
    candidate = addresses[-2 if len(addresses) > 1 else -1].strip()
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        # Traefik'siz çalışırken başlık yoktur. Bilinmeyen adresler tek sınırı paylaşır.
        return "0.0.0.0"  # noqa: S104 (dinlenen adres değil)


def trials_router(
    open_trial: OpenTrial,
    use_message: UseTrialMessage,
    sessions: TrialSessions,
    public_keys: list[dict[str, Any]],
) -> APIRouter:
    router = APIRouter(tags=["trial"])
    only_chat = [Depends(calling_service("chat"))]

    @router.post(
        "/v1/trial-sessions",
        operation_id="createTrialSession",
        status_code=status.HTTP_201_CREATED,
    )
    async def open_session(request: Request, body: OpenTrialBody) -> TrialSessionBody:
        try:
            opened = await open_trial(
                answer=body.turnstile_token, ip=visitor_ip(request), device_id=body.device_id
            )
        except TrialClosedError:
            raise ProblemError(*_PROBLEMS[TrialClosedError]) from None
        except BotCheckFailedError:
            raise ProblemError(403, "turnstile_failed") from None
        return TrialSessionBody(
            trial_session_id=opened.session_id,
            trial_token=opened.token,
            expires_at=opened.expires_at,
            messages_remaining=opened.messages_remaining,
        )

    @router.get(
        "/internal/trial-token-keys",
        operation_id="getTrialTokenKeys",
        dependencies=only_chat,
    )
    async def token_keys() -> TrialTokenKeys:
        return TrialTokenKeys(keys=public_keys)

    @router.get(
        "/internal/trial-sessions/{trial_session_id}",
        operation_id="getTrialSession",
        dependencies=only_chat,
    )
    async def get_session(trial_session_id: uuid.UUID) -> TrialSessionOwner:
        found = await sessions.find(trial_session_id)
        if found is None:
            raise ProblemError(404, "not_found")
        return TrialSessionOwner(
            trial_session_id=found.session_id, user_id=found.user_id, claimed_at=found.claimed_at
        )

    @router.post(
        "/internal/trial-sessions/{trial_session_id}/consume",
        operation_id="consumeTrialMessage",
        dependencies=only_chat,
    )
    async def consume(trial_session_id: uuid.UUID, body: ConsumeBody) -> ConsumeResult:
        message = TrialMessage(body.message_id, trial_session_id, body.retry_of)
        try:
            return ConsumeResult(messages_remaining=await use_message(message))
        except tuple(_PROBLEMS) as error:
            raise ProblemError(*_PROBLEMS[type(error)]) from None

    return router
