"""account'un imzaladığı misafir token'ını chat tanıyor mu? İkisi aynı adları ayrı ayrı yazıyor."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import httpx2
from account_service.adapters.trial_tokens import SignedTrialTokens as AccountTokens
from chat_service.adapters.account_trials import SignedTrialTokens as ChatTokens
from chat_service.domain.owner import Guest
from codit_platform.http_client import ServiceClient
from pydantic import SecretStr


def test_chat_accountun_tokenini_tanir() -> None:
    account = AccountTokens(SecretStr("tk1=" + "A" * 42 + "E="))
    session_id, now = uuid.uuid4(), datetime.now(UTC)
    token = account.issue(session_id, now, now + timedelta(days=7))

    async def read() -> Guest | None:
        transport = httpx2.MockTransport(
            lambda _: httpx2.Response(200, json={"keys": account.public_keys()})
        )
        async with ServiceClient("account", "http://account", transport=transport) as client:
            return await ChatTokens(client).read(token)

    assert asyncio.run(read()) == Guest(session_id)
