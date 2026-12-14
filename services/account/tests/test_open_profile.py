"""Profil açma senaryosu, bellek içi sahte bir depo ile."""

import dataclasses
import uuid
from datetime import UTC, datetime

import pytest

from account_service.application.consents import ListConsents
from account_service.application.open_profile import OpenProfile
from account_service.domain.consent import (
    ConsentDecision,
    ConsentDocument,
    ConsentPolicy,
    ConsentRecord,
)
from account_service.domain.profile import (
    AccountDeletedError,
    AssignedIds,
    NewProfile,
    Profile,
    TokenClaims,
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


class InMemoryIdentities:
    def __init__(self) -> None:
        self.saved: dict[str, TokenClaims] = {}
        self.available = True

    async def save_claims(self, subject: str, claims: TokenClaims) -> None:
        if not self.available:
            raise ConnectionError
        self.saved[subject] = claims


class StoredConsents:
    """Kullanıcının daha önce verdiği kararlar. Bu senaryoda yeni karar yazılmaz."""

    def __init__(self, *decisions: ConsentDecision) -> None:
        self._decisions = decisions

    async def latest(self, user_id: uuid.UUID) -> tuple[ConsentRecord, ...]:
        return tuple(ConsentRecord(decision, NOW) for decision in self._decisions)

    async def add(self, user_id: uuid.UUID, decisions: tuple[ConsentDecision, ...]) -> None:
        raise AssertionError("profil açarken onay yazılmaz")


POLICY = ConsentPolicy(
    required=(ConsentDocument("terms", "v2"), ConsentDocument("privacy_notice", "v1")),
    optional=(ConsentDocument("marketing", "v1"),),
)


def _open(
    profiles: InMemoryProfiles, identities: InMemoryIdentities, *decisions: ConsentDecision
) -> OpenProfile:
    return OpenProfile(profiles, identities, ListConsents(StoredConsents(*decisions), POLICY))


async def test_ilk_giris_profili_acar_ve_haber_verir() -> None:
    profiles = InMemoryProfiles()

    opened = await _open(profiles, InMemoryIdentities())("kc-1", "Ayşe Yılmaz")

    assert opened.created is True
    assert opened.profile.display_name == "Ayşe Yılmaz"
    (workspace,) = opened.profile.memberships
    assert profiles.events == [UserRegistered(opened.profile.user_id, workspace.workspace_id, None)]


async def test_sonraki_giriste_yeni_profil_acilmaz() -> None:
    profiles = InMemoryProfiles()
    first = await _open(profiles, InMemoryIdentities())("kc-1", "Ayşe Yılmaz")

    second = await _open(profiles, InMemoryIdentities())("kc-1", "Ayşe Demir")

    assert second.created is False
    assert second.profile == first.profile
    assert len(profiles.events) == 1


async def test_ayni_anda_gelen_ikinci_istek_acilmis_profili_alir() -> None:
    other = InMemoryProfiles()
    winner = await _open(other, InMemoryIdentities())("kc-1", "Ayşe Yılmaz")
    (workspace,) = winner.profile.memberships
    profiles = InMemoryProfiles()
    profiles.opened_meanwhile = NewProfile(
        "kc-1", winner.profile.user_id, winner.profile.display_name, workspace
    )

    opened = await _open(profiles, InMemoryIdentities())("kc-1", "Ayşe Yılmaz")

    assert opened.created is False
    assert opened.profile.user_id == winner.profile.user_id


async def test_silinmis_hesap_yeniden_acilmaz() -> None:
    profiles = InMemoryProfiles()
    opened = await _open(profiles, InMemoryIdentities())("kc-1", "Ayşe Yılmaz")
    profiles.profiles["kc-1"] = dataclasses.replace(opened.profile, deleted_at=NOW)

    identities = InMemoryIdentities()
    with pytest.raises(AccountDeletedError):
        await _open(profiles, identities)("kc-1", "Ayşe Yılmaz")

    assert identities.saved == {}


async def test_kimlikler_giris_sistemine_yazilir() -> None:
    identities = InMemoryIdentities()

    opened = await _open(InMemoryProfiles(), identities)("kc-1", "Ayşe Yılmaz")

    assert identities.saved == {"kc-1": TokenClaims(opened.profile.ids)}


async def test_yazilamazsa_profil_acik_kalir_ve_sonraki_giriste_yeniden_denenir() -> None:
    profiles, identities = InMemoryProfiles(), InMemoryIdentities()
    identities.available = False
    with pytest.raises(ConnectionError):
        await _open(profiles, identities)("kc-1", "Ayşe Yılmaz")

    identities.available = True
    opened = await _open(profiles, identities)("kc-1", "Ayşe Yılmaz")

    assert opened.created is False
    assert identities.saved == {"kc-1": TokenClaims(opened.profile.ids)}
    assert len(profiles.events) == 1


async def test_token_kimlikleri_zaten_tasiyorsa_yeniden_yazilmaz() -> None:
    profiles, identities = InMemoryProfiles(), InMemoryIdentities()
    opened = await _open(profiles, identities)("kc-1", "Ayşe Yılmaz")
    identities.saved.clear()

    await _open(profiles, identities)("kc-1", "Ayşe Yılmaz", TokenClaims(opened.profile.ids))

    assert identities.saved == {}


async def test_tokendaki_kimlik_yanlissa_duzeltilir() -> None:
    profiles, identities = InMemoryProfiles(), InMemoryIdentities()
    opened = await _open(profiles, identities)("kc-1", "Ayşe Yılmaz")
    identities.saved.clear()
    wrong = TokenClaims(AssignedIds(uuid.uuid4(), opened.profile.ids.workspace_ids))

    await _open(profiles, identities)("kc-1", "Ayşe Yılmaz", wrong)

    assert identities.saved == {"kc-1": TokenClaims(opened.profile.ids)}


async def test_zorunlu_onaylar_surumuyle_yazilir_istege_bagli_yazilmaz() -> None:
    identities = InMemoryIdentities()
    old_terms = ConsentDecision("terms", "v1", granted=True)
    marketing = ConsentDecision("marketing", "v1", granted=True)

    opened = await _open(InMemoryProfiles(), identities, old_terms, marketing)("kc-1", "Ayşe")

    assert identities.saved == {"kc-1": TokenClaims(opened.profile.ids, frozenset({"terms:v1"}))}


async def test_tokendaki_onaylar_eskiyse_yeniden_yazilir() -> None:
    profiles, identities = InMemoryProfiles(), InMemoryIdentities()
    open_profile = _open(profiles, identities, ConsentDecision("terms", "v2", granted=True))
    opened = await open_profile("kc-1", "Ayşe")
    current = TokenClaims(opened.profile.ids, frozenset({"terms:v2"}))
    identities.saved.clear()

    await open_profile("kc-1", "Ayşe", current)
    assert identities.saved == {}

    await open_profile("kc-1", "Ayşe", TokenClaims(opened.profile.ids))
    assert identities.saved == {"kc-1": current}
