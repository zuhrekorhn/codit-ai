"""Saklama süresi dolan hesapların silinmesi: 25 gün sonra kimlik, 3 yıl sonra bütün satırlar."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
from codit_platform.cleanup import clean_up
from codit_platform.db import create_engine
from sqlalchemy import Row, Table, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from account_service.adapters.cleanup import cleanup_steps
from account_service.adapters.consents import SqlConsentRepository
from account_service.adapters.deletions import SqlAccountDeletions
from account_service.adapters.profiles import SqlProfileRepository
from account_service.adapters.tables import (
    consents,
    metadata,
    users,
    workspace_members,
    workspaces,
)
from account_service.application.delete_account import CloseIdentities, EraseIdentities
from account_service.domain.consent import ConsentDecision
from account_service.domain.profile import UserRegistered, new_profile
from account_service.ports.identities import IdentityProviderUnavailableError

pytestmark = pytest.mark.anyio
TABLES = (users, workspaces, workspace_members, consents)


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


class InMemoryIdentities:
    """Keycloak'ın yerine geçer. broken içindeki kişilere ulaşılamaz."""

    def __init__(self) -> None:
        self.broken: set[str] = set()
        self.closed: list[str] = []
        self.erased: list[str] = []

    async def close(self, subject: str) -> None:
        if subject in self.broken:
            raise IdentityProviderUnavailableError
        self.closed.append(subject)

    async def remove_admin_role(self, subject: str) -> None:
        """Buradaki hesapların hiçbiri yönetici değil."""

    async def erase(self, subject: str) -> None:
        if subject in self.broken:
            raise IdentityProviderUnavailableError
        self.erased.append(subject)


@pytest.fixture
def identities() -> InMemoryIdentities:
    return InMemoryIdentities()


async def _account(engine: AsyncEngine, subject: str, *, deleted: timedelta | None) -> uuid.UUID:
    """Onay vermiş bir kullanıcı. deleted kadar önce hesabını sildi, None ise hesabı açık."""
    profile = new_profile(subject, "Ayşe Yılmaz")
    event = UserRegistered(profile.user_id, profile.workspace.workspace_id)
    await SqlProfileRepository(engine).add(profile, event)
    await SqlConsentRepository(engine).add(
        profile.user_id, (ConsentDecision("terms", "v1", granted=True),)
    )
    if deleted is not None:
        await SqlAccountDeletions(engine).delete(profile.user_id)
        async with engine.begin() as connection:
            await connection.execute(
                update(users)
                .where(users.c.id == profile.user_id)
                .values(deleted_at=func.now() - deleted)
            )
    return profile.user_id


async def _rows(engine: AsyncEngine, table: Table) -> list[Row[Any]]:
    async with engine.connect() as connection:
        return list((await connection.execute(select(table).order_by(table.c.created_at))).all())


async def test_yirmi_bes_gun_sonra_kimlik_silinir_onay_gecmisi_kalir(
    engine: AsyncEngine, identities: InMemoryIdentities
) -> None:
    user_id = await _account(engine, "kc-old", deleted=timedelta(days=25, minutes=1))
    consents_before = await _rows(engine, consents)

    await EraseIdentities(SqlAccountDeletions(engine), identities)()

    assert identities.erased == ["kc-old"]
    (user,) = await _rows(engine, users)
    assert user.id == user_id
    assert "kc-old" not in user.keycloak_sub
    assert "Ayşe" not in user.display_name
    assert user.identity_erased_at is not None
    assert await _rows(engine, consents) == consents_before


async def test_acik_ve_yeni_silinmis_hesabin_kimligine_dokunulmaz(
    engine: AsyncEngine, identities: InMemoryIdentities
) -> None:
    await _account(engine, "kc-open", deleted=None)
    await _account(engine, "kc-recent", deleted=timedelta(days=24, hours=23))

    await EraseIdentities(SqlAccountDeletions(engine), identities)()

    assert identities.erased == []
    assert [row.keycloak_sub for row in await _rows(engine, users)] == ["kc-open", "kc-recent"]


async def test_silinemeyen_kimlik_digerlerini_durdurmaz_sonra_yeniden_denenir(
    engine: AsyncEngine, identities: InMemoryIdentities
) -> None:
    await _account(engine, "kc-1", deleted=timedelta(days=27))
    await _account(engine, "kc-2", deleted=timedelta(days=26))
    erase = EraseIdentities(SqlAccountDeletions(engine), identities)
    identities.broken = {"kc-1"}

    # False: worker bu turu başarılı saymaz.
    assert await erase() is False
    assert identities.erased == ["kc-2"]
    assert (await _rows(engine, users))[0].keycloak_sub == "kc-1"

    identities.broken = set()
    assert await erase() is True
    assert await erase() is True
    assert identities.erased == ["kc-2", "kc-1"]


async def test_kapatilamayan_giris_digerlerini_durdurmaz_sonra_yeniden_denenir(
    engine: AsyncEngine, identities: InMemoryIdentities
) -> None:
    await _account(engine, "kc-1", deleted=timedelta(minutes=2))
    await _account(engine, "kc-2", deleted=timedelta(minutes=1))
    close = CloseIdentities(SqlAccountDeletions(engine), identities)
    identities.broken = {"kc-1"}

    # False: worker bu turu başarılı saymaz.
    assert await close() is False
    assert identities.closed == ["kc-2"]

    identities.broken = set()
    assert await close() is True
    assert await close() is True
    assert identities.closed == ["kc-2", "kc-1"]


async def test_kimligi_silinen_hesap_kapatilmayi_beklemez(
    engine: AsyncEngine, identities: InMemoryIdentities
) -> None:
    await _account(engine, "kc-1", deleted=timedelta(days=26))
    deletions = SqlAccountDeletions(engine)
    await EraseIdentities(deletions, identities)()

    await CloseIdentities(deletions, identities)()

    assert identities.closed == []


async def test_kimligi_silinen_kisi_yeniden_uye_olabilir(
    engine: AsyncEngine, identities: InMemoryIdentities
) -> None:
    await _account(engine, "kc-1", deleted=timedelta(days=26))
    await EraseIdentities(SqlAccountDeletions(engine), identities)()

    # Aynı e-postayla kaydolunca Keycloak yeni bir kimlik verir.
    await _account(engine, "kc-2", deleted=None)

    profile = await SqlProfileRepository(engine).by_subject("kc-2")
    assert profile is not None
    assert profile.deleted_at is None


async def test_uc_yil_sonra_hesaptan_hicbir_satir_kalmaz(
    engine: AsyncEngine, identities: InMemoryIdentities
) -> None:
    await _account(engine, "kc-old", deleted=timedelta(days=1097))
    recent = await _account(engine, "kc-recent", deleted=timedelta(days=1095))
    active = await _account(engine, "kc-open", deleted=None)
    await EraseIdentities(SqlAccountDeletions(engine), identities)()

    await clean_up(cleanup_steps(engine), asyncio.Event())

    assert {row.id for row in await _rows(engine, users)} == {recent, active}
    assert [len(await _rows(engine, table)) for table in TABLES] == [2, 2, 2, 2]


async def test_kimligi_silinememis_hesap_uc_yil_sonra_da_kalir(engine: AsyncEngine) -> None:
    # Satır silinseydi Keycloak'taki kaydın kime ait olduğu bir daha bulunamazdı.
    await _account(engine, "kc-old", deleted=timedelta(days=1097))

    await clean_up(cleanup_steps(engine), asyncio.Event())

    assert [len(await _rows(engine, table)) for table in TABLES] == [1, 1, 1, 1]
