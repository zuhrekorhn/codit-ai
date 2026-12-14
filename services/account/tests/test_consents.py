"""Onay kuralları: onay senaryoları, bellek içi sahte bir depo ile."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from account_service.application.consents import ListConsents, RecordConsents
from account_service.domain.consent import (
    ConsentDecision,
    ConsentDocument,
    ConsentPolicy,
    ConsentRecord,
    ConsentState,
    InvalidConsentListError,
    OutdatedDocumentVersionError,
    RequiredConsentCannotBeRevokedError,
)
from account_service.domain.profile import AssignedIds, TokenClaims

pytestmark = pytest.mark.anyio
IDS = AssignedIds(uuid.uuid4(), frozenset({uuid.uuid4()}))
OTHER = AssignedIds(uuid.uuid4(), frozenset({uuid.uuid4()}))
START = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class InMemoryConsents:
    """Gerçek depo gibi her tür için en son "evet"i ve en son "hayır"ı döner."""

    def __init__(self) -> None:
        self.rows: list[tuple[uuid.UUID, ConsentRecord]] = []

    async def latest(self, user_id: uuid.UUID) -> tuple[ConsentRecord, ...]:
        found = {
            (record.decision.consent_type, record.decision.granted): record
            for owner, record in self.rows
            if owner == user_id
        }
        return tuple(found.values())

    async def add(self, user_id: uuid.UUID, decisions: tuple[ConsentDecision, ...]) -> None:
        now = START + timedelta(minutes=len(self.rows))
        self.rows += [(user_id, ConsentRecord(decision, now)) for decision in decisions]

    @property
    def decisions(self) -> list[ConsentDecision]:
        return [record.decision for _, record in self.rows]


class InMemoryIdentities:
    def __init__(self) -> None:
        self.saved: list[tuple[str, TokenClaims]] = []

    async def save_claims(self, subject: str, claims: TokenClaims) -> None:
        self.saved.append((subject, claims))


class _Record:
    """RecordConsents'i hep aynı kişi (kc-1) için çağırır."""

    def __init__(self, record: RecordConsents) -> None:
        self._record = record

    async def __call__(
        self,
        ids: AssignedIds,
        decisions: list[ConsentDecision],
        token: TokenClaims | None = None,
    ) -> tuple[ConsentState, ...]:
        return await self._record("kc-1", ids, decisions, token)


def _record(
    consents: InMemoryConsents,
    policy: ConsentPolicy,
    identities: InMemoryIdentities | None = None,
) -> _Record:
    return _Record(RecordConsents(consents, policy, identities or InMemoryIdentities()))


def _policy(terms: str = "v1", marketing: str = "v1") -> ConsentPolicy:
    return ConsentPolicy(
        required=(ConsentDocument("terms", terms), ConsentDocument("privacy_notice", "v1")),
        optional=(ConsentDocument("marketing", marketing),),
    )


TERMS = ConsentDecision("terms", "v1", granted=True)
NOTICE = ConsentDecision("privacy_notice", "v1", granted=True)
MARKETING = ConsentDecision("marketing", "v1", granted=True)
NO_MARKETING = ConsentDecision("marketing", "v1", granted=False)


def _missing(states: tuple[ConsentState, ...]) -> list[str]:
    return [state.document.consent_type for state in states if state.missing]


def _latest(state: ConsentState) -> ConsentDecision | None:
    return state.latest.decision if state.latest else None


async def test_yeni_kullanicida_zorunlu_onaylar_eksiktir() -> None:
    states = await ListConsents(InMemoryConsents(), _policy())(IDS.user_id)

    assert [(s.document.consent_type, s.required, s.latest) for s in states] == [
        ("terms", True, None),
        ("privacy_notice", True, None),
        ("marketing", False, None),
    ]
    assert _missing(states) == ["terms", "privacy_notice"]


async def test_onay_verince_eksik_kalmaz() -> None:
    states = await _record(InMemoryConsents(), _policy())(IDS, [TERMS, NOTICE])

    assert _missing(states) == []
    assert states[0].latest == ConsentRecord(TERMS, START)


async def test_baskasinin_onayi_sayilmaz() -> None:
    consents = InMemoryConsents()
    await _record(consents, _policy())(OTHER, [TERMS, NOTICE])

    states = await ListConsents(consents, _policy())(IDS.user_id)

    assert _missing(states) == ["terms", "privacy_notice"]


async def test_metnin_surumu_degisince_onay_yeniden_istenir() -> None:
    consents = InMemoryConsents()
    await _record(consents, _policy())(IDS, [TERMS, NOTICE])

    states = await ListConsents(consents, _policy(terms="v2"))(IDS.user_id)

    assert _missing(states) == ["terms"]
    assert _latest(states[0]) == TERMS


async def test_geri_alma_eski_satiri_degistirmez() -> None:
    consents = InMemoryConsents()
    record = _record(consents, _policy())
    await record(IDS, [MARKETING])

    states = await record(IDS, [NO_MARKETING])

    assert consents.decisions == [MARKETING, NO_MARKETING]
    assert _latest(states[2]) == NO_MARKETING


async def test_geri_alma_son_onaylanan_surumle_yazilir() -> None:
    consents = InMemoryConsents()
    await _record(consents, _policy())(IDS, [MARKETING])

    revoked = ConsentDecision("marketing", "uydurma", granted=False)
    await _record(consents, _policy(marketing="v2"))(IDS, [revoked])

    assert consents.decisions[-1] == NO_MARKETING


async def test_hic_onaylamayanin_hayiri_guncel_surumle_yazilir() -> None:
    consents = InMemoryConsents()
    await _record(consents, _policy())(IDS, [NO_MARKETING])

    await _record(consents, _policy(marketing="v2"))(IDS, [NO_MARKETING])

    assert consents.decisions[-1] == ConsentDecision("marketing", "v2", granted=False)


@pytest.mark.parametrize(
    ("decision", "error"),
    [
        (ConsentDecision("marketing", "v0", granted=True), OutdatedDocumentVersionError),
        (ConsentDecision("terms", "v1", granted=False), RequiredConsentCannotBeRevokedError),
        (ConsentDecision("cross_border_transfer", "v1", granted=True), InvalidConsentListError),
        # Aynı tür listede ikinci kez geçiyor.
        (ConsentDecision("privacy_notice", "v1", granted=True), InvalidConsentListError),
    ],
)
async def test_biri_gecersizse_hicbiri_kaydedilmez(
    decision: ConsentDecision, error: type[Exception]
) -> None:
    consents = InMemoryConsents()

    with pytest.raises(error):
        await _record(consents, _policy())(IDS, [NOTICE, decision])

    assert consents.rows == []


def test_ayni_tur_hem_zorunlu_hem_istege_bagli_olamaz() -> None:
    with pytest.raises(ValueError, match="more than once"):
        ConsentPolicy((ConsentDocument("terms", "v1"),), (ConsentDocument("terms", "v1"),))


async def test_zorunlu_onaylar_tokena_yazilir() -> None:
    identities = InMemoryIdentities()

    await _record(InMemoryConsents(), _policy(), identities)(IDS, [TERMS, NOTICE, MARKETING])

    granted = frozenset({"terms:v1", "privacy_notice:v1"})
    assert identities.saved == [("kc-1", TokenClaims(IDS, granted))]


async def test_token_guncelse_yeniden_yazilmaz() -> None:
    consents, identities = InMemoryConsents(), InMemoryIdentities()
    await _record(consents, _policy())(IDS, [TERMS])
    token = TokenClaims(IDS, frozenset({"terms:v1"}))

    await _record(consents, _policy(), identities)(IDS, [NO_MARKETING], token)

    assert identities.saved == []


async def test_keycloaka_yazilamazsa_onay_kayitli_kalir() -> None:
    class Unavailable(InMemoryIdentities):
        async def save_claims(self, subject: str, claims: TokenClaims) -> None:
            raise ConnectionError

    consents = InMemoryConsents()

    with pytest.raises(ConnectionError):
        await _record(consents, _policy(), Unavailable())(IDS, [TERMS])

    assert consents.decisions == [TERMS]
