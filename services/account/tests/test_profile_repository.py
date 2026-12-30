"""Profillerin gerçek PostgreSQL'de saklanması."""

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from codit_platform.db import create_engine
from jsonschema import Draft202012Validator
from pydantic import SecretStr
from sqlalchemy import Table, func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from account_service.adapters.consents import SqlConsentRepository
from account_service.adapters.profiles import SqlProfileRepository
from account_service.adapters.tables import metadata, outbox, users, workspace_members, workspaces
from account_service.adapters.trial_tokens import SignedTrialTokens
from account_service.adapters.trials import SqlTrialSessions
from account_service.application.check_signup import CheckSignup
from account_service.application.consents import ImportSignupConsents
from account_service.application.open_profile import OpenProfile
from account_service.domain.consent import ConsentDocument, ConsentPolicy
from account_service.domain.profile import TokenClaims, UserRegistered, new_profile
from account_service.domain.signup import OpenTo, SignupRule

pytestmark = pytest.mark.anyio
EVENTS = Path(__file__).resolve().parents[3] / "contracts" / "events"


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


class NoIdentities:
    """Üyelik herkese açık, giriş sistemi hiçbir şey bilmiyor."""

    async def read(self) -> SignupRule:
        return SignupRule(OpenTo.EVERYONE)

    async def verified_email(self, subject: str) -> str | None:
        return None

    async def add(self, subject: str) -> None: ...

    async def save_claims(self, subject: str, claims: TokenClaims) -> None: ...

    async def approved_documents(self, subject: str) -> tuple[ConsentDocument, ...]:
        return ()


def _open(engine: AsyncEngine) -> OpenProfile:
    policy = ConsentPolicy(required=(ConsentDocument("terms", "v1"),))
    identities = NoIdentities()
    import_consents = ImportSignupConsents(SqlConsentRepository(engine), policy, identities)
    trials = SqlTrialSessions(engine)
    tokens = SignedTrialTokens(SecretStr("tk1=" + "A" * 42 + "E="))
    check = CheckSignup(identities, identities, identities)
    return OpenProfile(
        SqlProfileRepository(engine), identities, import_consents, trials, tokens, check
    )


async def _count(engine: AsyncEngine, table: Table) -> int:
    async with engine.connect() as connection:
        return (await connection.execute(select(func.count()).select_from(table))).scalar_one()


async def test_acilan_profil_alani_ve_uyeligiyle_okunur(engine: AsyncEngine) -> None:
    opened = await _open(engine)("kc-1", "Ayşe Yılmaz")

    profile = await SqlProfileRepository(engine).by_subject("kc-1")
    assert profile == opened.profile
    assert profile is not None
    assert profile.display_name == "Ayşe Yılmaz"
    assert [(m.name, m.kind, m.role) for m in profile.memberships] == [
        ("Kişisel alan", "personal", "owner")
    ]


async def test_taninmayan_kisi_bulunamaz(engine: AsyncEngine) -> None:
    assert await SqlProfileRepository(engine).by_subject("kc-yok") is None


async def test_olay_sozlesmeye_uygun_yazilir(engine: AsyncEngine) -> None:
    opened = await _open(engine)("kc-1", "Ayşe Yılmaz")

    async with engine.connect() as connection:
        event = (await connection.execute(select(outbox))).one()
    schema = json.loads((EVENTS / "user.registered.v1.json").read_text(encoding="utf-8"))
    assert (event.event_type, event.event_version) == ("user.registered", 1)
    Draft202012Validator(
        schema["properties"]["payload"], format_checker=Draft202012Validator.FORMAT_CHECKER
    ).validate(event.payload)
    assert event.payload["user_id"] == str(opened.profile.user_id)
    assert event.payload["workspace_id"] == str(opened.profile.memberships[0].workspace_id)


async def test_ayni_anda_gelen_istekler_tek_profil_acar(engine: AsyncEngine) -> None:
    open_profile = _open(engine)

    results = await asyncio.gather(*(open_profile("kc-1", "Ayşe Yılmaz") for _ in range(5)))

    assert sorted(result.created for result in results) == [False, False, False, False, True]
    assert len({result.profile.user_id for result in results}) == 1
    assert [await _count(engine, t) for t in (users, workspaces, outbox)] == [1, 1, 1]


async def test_bir_parca_yazilamazsa_hicbiri_kaydedilmez(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(text("DROP TABLE tbl_outbox"))
    profile = new_profile("kc-1", "Ayşe Yılmaz")

    with pytest.raises(DBAPIError):
        await SqlProfileRepository(engine).add(
            profile, UserRegistered(profile.user_id, profile.workspace.workspace_id)
        )

    counts = [await _count(engine, t) for t in (users, workspaces, workspace_members)]
    assert counts == [0, 0, 0]
