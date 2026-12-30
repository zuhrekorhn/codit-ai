"""account'un deneme oturumu uçları (contracts/openapi/account.yaml, /internal/trial-*)."""

import logging
import uuid

import jwt
from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError
from codit_platform.signing_keys import InvalidTokenError, SigningKeys

from chat_service.domain.owner import Guest
from chat_service.ports.trial_allowance import (
    TrialClosedError,
    TrialExhaustedError,
    TrialSessionClaimedError,
    TrialSessionNotFoundError,
)

logger = logging.getLogger(__name__)

KEYS_PATH = "/internal/trial-token-keys"
ALGORITHM = "ES256"
ISSUER = "codit-account"
AUDIENCE = "codit-trial"
# Sunucuların saatleri arasında hoş görülen fark.
LEEWAY_SECONDS = 10

_REFUSALS: dict[str, type[Exception]] = {
    "trial_closed": TrialClosedError,
    "trial_exhausted": TrialExhaustedError,
    "trial_session_claimed": TrialSessionClaimedError,
    "not_found": TrialSessionNotFoundError,
}


class SignedTrialTokens:
    """Misafir token'ını account'a her istekte sormadan, imzasından doğrular."""

    def __init__(self, account: ServiceClient) -> None:
        self._keys = SigningKeys(account, KEYS_PATH, ALGORITHM)

    async def read(self, token: str) -> Guest | None:
        try:
            key = await self._keys.key(jwt.get_unverified_header(token).get("kid"))
            claims = jwt.decode(
                token,
                key,
                algorithms=[ALGORITHM],
                audience=AUDIENCE,
                issuer=ISSUER,
                leeway=LEEWAY_SECONDS,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
            return Guest(uuid.UUID(claims["sub"]))
        except (InvalidTokenError, jwt.PyJWTError, ValueError) as error:
            logger.info("trial.token_rejected", extra={"reason": type(error).__name__})
            return None


class AccountTrialOwners:
    """client, chat'in servis token'ını taşıyan ServiceClient olmalıdır."""

    def __init__(self, account: ServiceClient) -> None:
        self._account = account

    async def owner_of(self, guest: Guest) -> uuid.UUID | None:
        path = f"/internal/trial-sessions/{guest.trial_session_id}"
        try:
            response = await self._account.get(path)
        except ServiceTokenError as error:
            logger.error("account.token_refused")
            raise ServiceUnavailableError(self._account.service) from error
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            logger.error("account.session_refused", extra={"status": response.status_code})
            raise ServiceUnavailableError(self._account.service)
        owner = response.json()["user_id"]
        return None if owner is None else uuid.UUID(owner)


class AccountTrialAllowance:
    """client, chat'in servis token'ını taşıyan ServiceClient olmalıdır."""

    def __init__(self, account: ServiceClient) -> None:
        self._account = account

    async def use(self, guest: Guest, request_id: uuid.UUID, *, retry_of: uuid.UUID | None) -> None:
        body = {"message_id": str(request_id)}
        if retry_of is not None:
            body["retry_of"] = str(retry_of)
        path = f"/internal/trial-sessions/{guest.trial_session_id}/consume"
        try:
            response = await self._account.post(path, json=body)
        except ServiceTokenError as error:
            logger.error("account.token_refused")
            raise ServiceUnavailableError(self._account.service) from error
        if response.status_code == 200:
            return
        code = response.json().get("code") if 400 <= response.status_code < 500 else None
        if code in _REFUSALS:
            raise _REFUSALS[code]
        # Yetki ya da kod hatası. Misafir bunu düzeltemez, ona 503 döner.
        logger.error(
            "account.consume_refused", extra={"status": response.status_code, "code": code}
        )
        raise ServiceUnavailableError(self._account.service)
