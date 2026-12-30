"""Profil açma senaryosu, bellek içi sahte bir depo ile."""

import dataclasses
import uuid
from datetime import UTC, datetime

import pytest

from account_service.application.check_signup import CheckSignup
from account_service.application.consents import ImportSignupConsents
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
from account_service.domain.signup import OpenTo, SignupNotAllowedError, SignupRule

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


class SignupForm:
    """Üye olurken işaretlenen metinler."""

    def __init__(self, *approved: ConsentDocument) -> None:
        self._approved = approved

    async def approved_documents(self, subject: str) -> tuple[ConsentDocument, ...]:
        assert subject == "kc-1"
        return self._approved


class StoredConsents:
    def __init__(self, *decisions: ConsentDecision) -> None:
        self.decisions = decisions

    async def latest(self, user_id: uuid.UUID) -> tuple[ConsentRecord, ...]:
        return tuple(ConsentRecord(decision, NOW) for decision in self.decisions)

    async def add(self, user_id: uuid.UUID, decisions: tuple[ConsentDecision, ...]) -> None:
        self.decisions += decisions


class Trials:
    """Misafir oturumu olmayan girişler. Oturumlu girişi test_me_api.py dener."""

    def read(self, token: str) -> uuid.UUID | None:
        return None

    async def claim(self, session_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        return False


class Rule:
    """Üyelik kuralı ve kişinin doğruladığı adres."""

    def __init__(self, rule: SignupRule, email: str | None) -> None:
        self._rule = rule
        self._email = email
        self.rejected: list[str] = []

    async def read(self) -> SignupRule:
        return self._rule

    async def verified_email(self, subject: str) -> str | None:
        assert subject == "kc-1"
        return self._email

    async def add(self, subject: str) -> None:
        self.rejected.append(subject)


ANYONE = Rule(SignupRule(OpenTo.EVERYONE), None)

POLICY = ConsentPolicy(
    required=(ConsentDocument("terms", "v2"), ConsentDocument("privacy_notice", "v1")),
    optional=(ConsentDocument("marketing", "v1"),),
)


def _open(
    profiles: InMemoryProfiles,
    identities: InMemoryIdentities,
    *decisions: ConsentDecision,
    rule: Rule = ANYONE,
) -> OpenProfile:
    consents = StoredConsents(*decisions)
    return _open_after_signup(profiles, identities, consents, SignupForm(), rule)


def _open_after_signup(
    profiles: InMemoryProfiles,
    identities: InMemoryIdentities,
    consents: StoredConsents,
    form: SignupForm,
    rule: Rule = ANYONE,
) -> OpenProfile:
    return OpenProfile(
        profiles,
        identities,
        ImportSignupConsents(consents, POLICY, form),
        Trials(),
        Trials(),
        CheckSignup(rule, rule, rule),
    )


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


TERMS = ConsentDocument("terms", "v2")
NOTICE = ConsentDocument("privacy_notice", "v1")
MARKETING = ConsentDocument("marketing", "v1")


async def test_kayit_formundaki_onaylar_ilk_giriste_kaydedilir() -> None:
    identities, consents = InMemoryIdentities(), StoredConsents()
    form = SignupForm(TERMS, NOTICE, MARKETING)

    opened = await _open_after_signup(InMemoryProfiles(), identities, consents, form)(
        "kc-1", "Ayşe"
    )

    assert consents.decisions == (
        ConsentDecision("terms", "v2", granted=True),
        ConsentDecision("privacy_notice", "v1", granted=True),
        ConsentDecision("marketing", "v1", granted=True),
    )
    assert [state.missing for state in opened.consents] == [False, False, False]
    required = frozenset({"terms:v2", "privacy_notice:v1"})
    assert identities.saved == {"kc-1": TokenClaims(opened.profile.ids, required)}


async def test_formdaki_eski_surum_ve_sorulmayan_metin_kaydedilmez() -> None:
    consents = StoredConsents()
    old_terms = ConsentDocument("terms", "v1")
    not_asked = ConsentDocument("cross_border_transfer", "v1")
    form = SignupForm(old_terms, NOTICE, not_asked)

    opened = await _open_after_signup(InMemoryProfiles(), InMemoryIdentities(), consents, form)(
        "kc-1", "Ayşe"
    )

    assert consents.decisions == (ConsentDecision("privacy_notice", "v1", granted=True),)
    assert [state.missing for state in opened.consents] == [True, False, False]


async def test_geri_alinan_izin_sonraki_giriste_geri_gelmez() -> None:
    revoked = ConsentDecision("marketing", "v1", granted=False)
    consents = StoredConsents(revoked)

    await _open_after_signup(
        InMemoryProfiles(), InMemoryIdentities(), consents, SignupForm(TERMS, NOTICE, MARKETING)
    )("kc-1", "Ayşe")

    assert consents.decisions == (revoked,)


CODIT_ONLY = SignupRule(OpenTo.DOMAINS, ("codit.com",))


@pytest.mark.parametrize("email", ["ayse@baska.com", None])
async def test_alan_adi_uymayan_ya_da_adresi_dogrulanmamis_kisi_uye_olamaz(
    email: str | None,
) -> None:
    profiles, identities = InMemoryProfiles(), InMemoryIdentities()
    rule = Rule(CODIT_ONLY, email)

    with pytest.raises(SignupNotAllowedError):
        await _open(profiles, identities, rule=rule)("kc-1", "Ayşe Yılmaz")

    assert rule.rejected == ["kc-1"]
    assert (profiles.profiles, profiles.events, identities.saved) == ({}, [], {})


async def test_alan_adi_uyan_kisi_uye_olur() -> None:
    rule = Rule(CODIT_ONLY, "ayse@codit.com")

    opened = await _open(InMemoryProfiles(), InMemoryIdentities(), rule=rule)("kc-1", "Ayşe")

    assert opened.created is True


async def test_bugunku_uye_kural_degisince_de_girer() -> None:
    profiles = InMemoryProfiles()
    await _open(profiles, InMemoryIdentities())("kc-1", "Ayşe Yılmaz")

    rule = Rule(CODIT_ONLY, "ayse@baska.com")
    opened = await _open(profiles, InMemoryIdentities(), rule=rule)("kc-1", "Ayşe Yılmaz")

    assert opened.created is False


async def test_yonetici_kurala_takilmaz() -> None:
    rule = Rule(CODIT_ONLY, "ayse@baska.com")
    open_profile = _open(InMemoryProfiles(), InMemoryIdentities(), rule=rule)

    assert (await open_profile("kc-1", "Ayşe Yılmaz", is_admin=True)).created is True
