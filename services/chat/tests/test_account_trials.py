"""account'un deneme oturumu uçlarını çağıran istemci. account sahtedir."""

import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import jwt
import pytest
from codit_platform.http_client import ServiceClient, ServiceUnavailableError
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

from chat_service.adapters.account_trials import AccountTrialAllowance, SignedTrialTokens
from chat_service.domain.owner import Guest
from chat_service.ports.trial_allowance import (
    TrialClosedError,
    TrialExhaustedError,
    TrialSessionClaimedError,
    TrialSessionNotFoundError,
)

pytestmark = pytest.mark.anyio
KEY, OTHER_KEY = (ec.generate_private_key(ec.SECP256R1()) for _ in range(2))
GUEST = Guest(uuid.uuid4())
REQUEST, QUESTION = uuid.uuid4(), uuid.uuid4()


class Account:
    def __init__(self) -> None:
        self.response: tuple[int, dict[str, Any]] = (200, {"messages_remaining": 0})
        self.requests: list[tuple[str, Any]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/internal/trial-token-keys":
            key = json.loads(ECAlgorithm.to_jwk(KEY.public_key()))
            key |= {"kid": "tk1", "use": "sig", "alg": "ES256"}
            return httpx2.Response(200, json={"keys": [key]})
        self.requests.append((request.url.path, json.loads(request.content)))
        status_code, body = self.response
        return httpx2.Response(status_code, json=body)


@pytest.fixture
def account() -> Account:
    return Account()


@pytest.fixture
async def client(account: Account) -> AsyncIterator[ServiceClient]:
    transport = httpx2.MockTransport(account)
    async with ServiceClient("account", "http://account", transport=transport) as client:
        yield client


def _token(key: ec.EllipticCurvePrivateKey = KEY, **changes: Any) -> str:
    claims = {
        "iss": "codit-account",
        "aud": "codit-trial",
        "sub": str(GUEST.trial_session_id),
        "exp": datetime.now(UTC) + timedelta(days=7),
    } | changes
    return jwt.encode(claims, key, "ES256", headers={"kid": "tk1"})


async def test_misafir_tokenindan_taninir(client: ServiceClient) -> None:
    assert await SignedTrialTokens(client).read(_token()) == GUEST


@pytest.mark.parametrize(
    "token",
    [
        "bozuk",
        _token(OTHER_KEY),
        _token(exp=datetime.now(UTC) - timedelta(minutes=1)),
        _token(aud="codit-api"),
        _token(iss="baska"),
        _token(sub="kimlik-degil"),
        jwt.encode({"sub": str(GUEST.trial_session_id)}, "", "none", headers={"kid": "tk1"}),
    ],
    ids=[
        "bozuk",
        "baska-anahtar",
        "suresi-dolmus",
        "baska-hedef",
        "baska-imzaci",
        "sub",
        "imzasiz",
    ],
)
async def test_gecersiz_token_taninmaz(client: ServiceClient, token: str) -> None:
    assert await SignedTrialTokens(client).read(token) is None


async def test_hak_istegin_kimligiyle_kullanilir(client: ServiceClient, account: Account) -> None:
    allowance = AccountTrialAllowance(client)

    await allowance.use(GUEST, QUESTION, retry_of=None)
    await allowance.use(GUEST, REQUEST, retry_of=QUESTION)

    path = f"/internal/trial-sessions/{GUEST.trial_session_id}/consume"
    assert account.requests == [
        (path, {"message_id": str(QUESTION)}),
        (path, {"message_id": str(REQUEST), "retry_of": str(QUESTION)}),
    ]


@pytest.mark.parametrize(
    ("status_code", "code", "error"),
    [
        (429, "trial_exhausted", TrialExhaustedError),
        (403, "trial_closed", TrialClosedError),
        (409, "trial_session_claimed", TrialSessionClaimedError),
        (404, "not_found", TrialSessionNotFoundError),
        # Kod ya da yetki hatası. Misafire "hakkın bitti" denmemeli.
        (409, "message_id_conflict", ServiceUnavailableError),
        (403, "forbidden", ServiceUnavailableError),
        (500, "internal_error", ServiceUnavailableError),
    ],
)
async def test_reddedilen_hak(
    client: ServiceClient, account: Account, status_code: int, code: str, error: type[Exception]
) -> None:
    account.response = (status_code, {"code": code})

    with pytest.raises(error):
        await AccountTrialAllowance(client).use(GUEST, REQUEST, retry_of=None)
