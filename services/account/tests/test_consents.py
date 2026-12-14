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

pytestmark = pytest.mark.anyio
AYSE = uuid.uuid4()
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
    states = await ListConsents(InMemoryConsents(), _policy())(AYSE)

    assert [(s.document.consent_type, s.required, s.latest) for s in states] == [
        ("terms", True, None),
        ("privacy_notice", True, None),
        ("marketing", False, None),
    ]
    assert _missing(states) == ["terms", "privacy_notice"]


async def test_onay_verince_eksik_kalmaz() -> None:
    states = await RecordConsents(InMemoryConsents(), _policy())(AYSE, [TERMS, NOTICE])

    assert _missing(states) == []
    assert states[0].latest == ConsentRecord(TERMS, START)


async def test_baskasinin_onayi_sayilmaz() -> None:
    consents = InMemoryConsents()
    await RecordConsents(consents, _policy())(uuid.uuid4(), [TERMS, NOTICE])

    states = await ListConsents(consents, _policy())(AYSE)

    assert _missing(states) == ["terms", "privacy_notice"]


async def test_metnin_surumu_degisince_onay_yeniden_istenir() -> None:
    consents = InMemoryConsents()
    await RecordConsents(consents, _policy())(AYSE, [TERMS, NOTICE])

    states = await ListConsents(consents, _policy(terms="v2"))(AYSE)

    assert _missing(states) == ["terms"]
    assert _latest(states[0]) == TERMS


async def test_geri_alma_eski_satiri_degistirmez() -> None:
    consents = InMemoryConsents()
    record = RecordConsents(consents, _policy())
    await record(AYSE, [MARKETING])

    states = await record(AYSE, [NO_MARKETING])

    assert consents.decisions == [MARKETING, NO_MARKETING]
    assert _latest(states[2]) == NO_MARKETING


async def test_geri_alma_son_onaylanan_surumle_yazilir() -> None:
    consents = InMemoryConsents()
    await RecordConsents(consents, _policy())(AYSE, [MARKETING])

    revoked = ConsentDecision("marketing", "uydurma", granted=False)
    await RecordConsents(consents, _policy(marketing="v2"))(AYSE, [revoked])

    assert consents.decisions[-1] == NO_MARKETING


async def test_hic_onaylamayanin_hayiri_guncel_surumle_yazilir() -> None:
    consents = InMemoryConsents()
    await RecordConsents(consents, _policy())(AYSE, [NO_MARKETING])

    await RecordConsents(consents, _policy(marketing="v2"))(AYSE, [NO_MARKETING])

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
        await RecordConsents(consents, _policy())(AYSE, [NOTICE, decision])

    assert consents.rows == []


def test_ayni_tur_hem_zorunlu_hem_istege_bagli_olamaz() -> None:
    with pytest.raises(ValueError, match="more than once"):
        ConsentPolicy((ConsentDocument("terms", "v1"),), (ConsentDocument("terms", "v1"),))
