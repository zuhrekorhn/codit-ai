"""Profil açma senaryosu, bellek içi sahte bir depo ile."""

import dataclasses
from datetime import UTC, datetime

import pytest

from account_service.application.open_profile import OpenProfile
from account_service.domain.profile import (
    AccountDeletedError,
    NewProfile,
    Profile,
    UserRegistered,
)

pytestmark = pytest.mark.anyio
NOW = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class InMemoryProfiles:
    def __init__(self) -> None:
        self.profiles: dict[str, Profile] = {}
        self.events: list[UserRegistered] = []
        # Biz bakıp "yok" dedikten sonra başka bir isteğin açtığı profil.
        self.opened_meanwhile: NewProfile | None = None

    async def by_subject(self, subject: str) -> Profile | None:
        return self.profiles.get(subject)

    async def add(self, profile: NewProfile, event: UserRegistered) -> bool:
        if self.opened_meanwhile is not None:
            self._store(self.opened_meanwhile)
        if profile.subject in self.profiles:
            return False
        self._store(profile)
        self.events.append(event)
        return True

    def _store(self, profile: NewProfile) -> None:
        self.profiles[profile.subject] = Profile(
            profile.user_id, profile.display_name, NOW, (profile.workspace,)
        )


async def test_ilk_giris_profili_acar_ve_haber_verir() -> None:
    profiles = InMemoryProfiles()

    opened = await OpenProfile(profiles)("kc-1", "Ayşe Yılmaz")

    assert opened.created is True
    assert opened.profile.display_name == "Ayşe Yılmaz"
    (workspace,) = opened.profile.memberships
    assert profiles.events == [UserRegistered(opened.profile.user_id, workspace.workspace_id, None)]


async def test_sonraki_giriste_yeni_profil_acilmaz() -> None:
    profiles = InMemoryProfiles()
    first = await OpenProfile(profiles)("kc-1", "Ayşe Yılmaz")

    second = await OpenProfile(profiles)("kc-1", "Ayşe Demir")

    assert second.created is False
    assert second.profile == first.profile
    assert len(profiles.events) == 1


async def test_ayni_anda_gelen_ikinci_istek_acilmis_profili_alir() -> None:
    other = InMemoryProfiles()
    winner = await OpenProfile(other)("kc-1", "Ayşe Yılmaz")
    (workspace,) = winner.profile.memberships
    profiles = InMemoryProfiles()
    profiles.opened_meanwhile = NewProfile(
        "kc-1", winner.profile.user_id, winner.profile.display_name, workspace
    )

    opened = await OpenProfile(profiles)("kc-1", "Ayşe Yılmaz")

    assert opened.created is False
    assert opened.profile.user_id == winner.profile.user_id


async def test_silinmis_hesap_yeniden_acilmaz() -> None:
    profiles = InMemoryProfiles()
    opened = await OpenProfile(profiles)("kc-1", "Ayşe Yılmaz")
    profiles.profiles["kc-1"] = dataclasses.replace(opened.profile, deleted_at=NOW)

    with pytest.raises(AccountDeletedError):
        await OpenProfile(profiles)("kc-1", "Ayşe Yılmaz")
