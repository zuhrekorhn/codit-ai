"""Üyeliğe kabul edilmeyen kişinin kaydının silinmesi: gerçek PostgreSQL, sahte Keycloak."""

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx2
import pytest
from codit_platform.db import create_engine
from codit_platform.http_client import ServiceClient, ServiceTokenProvider
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from account_service.adapters.keycloak import KeycloakIdentityProvider
from account_service.adapters.profiles import SqlProfileRepository
from account_service.adapters.rejected_signups import SqlRejectedSignups
from account_service.adapters.signup_settings import SqlSignupSettings
from account_service.adapters.tables import metadata, rejected_signups, signup_settings
from account_service.application.erase_signups import EraseRejectedSignups
from account_service.domain.profile import UserRegistered, new_profile
from account_service.ports.identities import IdentityProviderUnavailableError

pytestmark = pytest.mark.anyio
OLD = timedelta(days=7, minutes=1)
SIGNED_UP = {"signup_terms": ["v1"]}


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
        rule = {"open_to": "domains", "domains": ["codit.com"]}
        await connection.execute(insert(signup_settings).values(rule))
    yield engine
    await engine.dispose()


class Keycloak:
    """Kimliği verilen kişileri bilen sahte Keycloak."""

    def __init__(self, **emails: str) -> None:
        self.users: dict[str, dict[str, Any]] = {
            subject: {"id": subject, "email": email, "attributes": SIGNED_UP}
            for subject, email in emails.items()
        }
        self.is_down = False
        # Silindiği anda taşıdığı e-posta. Keycloak'ın yönetici kaydına bu yazılır.
        self.deleted_as: list[str] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/token"):
            return httpx2.Response(200, json={"access_token": "t-1", "expires_in": 300})
        if self.is_down:
            return httpx2.Response(503)
        subject = request.url.path.rsplit("/", 1)[-1]
        if subject not in self.users:
            return httpx2.Response(404)
        if request.method == "PUT":
            self.users[subject] |= json.loads(request.content)
            return httpx2.Response(204)
        if request.method == "DELETE":
            self.deleted_as.append(self.users.pop(subject)["email"])
            return httpx2.Response(204)
        return httpx2.Response(200, json=self.users[subject])


def _erase(engine: AsyncEngine, keycloak: Keycloak) -> EraseRejectedSignups:
    transport = httpx2.MockTransport(keycloak)
    plain = ServiceClient("keycloak", "http://keycloak", transport=transport, retry_base_delay=0)
    token = ServiceTokenProvider(plain, client_id="account-service", client_secret="gizli")
    admin = ServiceClient(
        "keycloak", "http://keycloak", transport=transport, retry_base_delay=0, auth=token
    )
    return EraseRejectedSignups(
        SqlRejectedSignups(engine),
        SqlSignupSettings(engine),
        SqlProfileRepository(engine),
        KeycloakIdentityProvider(admin),
    )


async def _reject(engine: AsyncEngine, subject: str, age: timedelta = OLD) -> None:
    await SqlRejectedSignups(engine).add(subject)
    async with engine.begin() as connection:
        await connection.execute(
            update(rejected_signups)
            .where(rejected_signups.c.keycloak_sub == subject)
            .values(rejected_at=func.now() - age)
        )


async def _waiting(engine: AsyncEngine) -> set[str]:
    async with engine.connect() as connection:
        return set((await connection.execute(select(rejected_signups.c.keycloak_sub))).scalars())


async def test_yedi_gun_once_reddedilen_kisi_silinir(engine: AsyncEngine) -> None:
    keycloak = Keycloak(eski="a@baska.com", yeni="b@baska.com")
    await _reject(engine, "eski")
    await _reject(engine, "yeni", timedelta(days=6, hours=23))

    assert await _erase(engine, keycloak)() is True

    assert set(keycloak.users) == {"yeni"}
    assert keycloak.deleted_as == ["eski@silindi.invalid"]
    assert await _waiting(engine) == {"yeni"}


async def test_yeniden_deneyen_kisinin_suresi_bastan_baslar(engine: AsyncEngine) -> None:
    keycloak = Keycloak(eski="a@baska.com")
    await _reject(engine, "eski")
    await SqlRejectedSignups(engine).add("eski")

    await _erase(engine, keycloak)()

    assert set(keycloak.users) == {"eski"}


async def test_artik_uye_olabilen_ya_da_olmus_kisi_silinmez(engine: AsyncEngine) -> None:
    keycloak = Keycloak(uygun="a@codit.com", uye="b@baska.com", elle="c@baska.com")
    # Yöneticinin Keycloak'ta kendi açtığı hesapta formun izi yoktur.
    keycloak.users["elle"]["attributes"] = {}
    profile = new_profile("uye", "Ayşe Yılmaz")
    event = UserRegistered(profile.user_id, profile.workspace.workspace_id)
    await SqlProfileRepository(engine).add(profile, event)
    for subject in keycloak.users:
        await _reject(engine, subject)

    await _erase(engine, keycloak)()

    assert set(keycloak.users) == {"uygun", "uye", "elle"}
    assert await _waiting(engine) == set()


async def test_uyelik_herkese_acildiysa_kimse_silinmez(engine: AsyncEngine) -> None:
    keycloak = Keycloak(eski="a@baska.com")
    await _reject(engine, "eski")
    async with engine.begin() as connection:
        await connection.execute(update(signup_settings).values(open_to="everyone"))

    await _erase(engine, keycloak)()

    assert set(keycloak.users) == {"eski"}


async def test_keycloak_cevap_vermezse_kisi_listede_kalir(engine: AsyncEngine) -> None:
    keycloak = Keycloak(eski="a@baska.com")
    keycloak.is_down = True
    await _reject(engine, "eski")

    with pytest.raises(IdentityProviderUnavailableError):
        await _erase(engine, keycloak)()

    assert await _waiting(engine) == {"eski"}


async def test_kaydi_kalmamis_kisi_listeden_cikar(engine: AsyncEngine) -> None:
    await _reject(engine, "yok")

    await _erase(engine, Keycloak())()

    assert await _waiting(engine) == set()
