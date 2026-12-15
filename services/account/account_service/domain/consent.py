"""Onay metinleri ve kuralları (services/account/SCHEMA.md, tbl_consents ve ADR 0013)."""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

ConsentType = Literal[
    "terms", "privacy_notice", "product_improvement", "cross_border_transfer", "marketing"
]


@dataclass(frozen=True)
class ConsentDocument:
    """Kullanıcıya gösterilen bir metin ve güncel sürümü, ör. terms ve v1."""

    consent_type: ConsentType
    version: str


@dataclass(frozen=True)
class ConsentPolicy:
    """Kullanıcıya hangi metinlerin sorulduğu ve hangilerinin zorunlu olduğu."""

    required: tuple[ConsentDocument, ...]
    optional: tuple[ConsentDocument, ...] = ()

    def __post_init__(self) -> None:
        types = [document.consent_type for document in self.required + self.optional]
        if len(types) != len(set(types)):
            raise ValueError("a consent type is listed more than once")


@dataclass(frozen=True)
class ConsentDecision:
    """Kullanıcının bir metin için verdiği karar. granted False ise vermedi ya da geri aldı."""

    consent_type: ConsentType
    document_version: str
    granted: bool


@dataclass(frozen=True)
class ConsentRecord:
    """Kaydedilmiş bir karar."""

    decision: ConsentDecision
    decided_at: datetime


@dataclass(frozen=True)
class ConsentState:
    """Sorulan bir metnin bugünkü durumu. latest None ise kullanıcı hiç karar vermemiştir."""

    document: ConsentDocument
    required: bool
    latest: ConsentRecord | None = None

    @property
    def missing(self) -> bool:
        """Zorunlu ama verilmemiş ya da metnin eski sürümüne verilmiş."""
        approved = ConsentDecision(self.document.consent_type, self.document.version, granted=True)
        return self.required and (self.latest is None or self.latest.decision != approved)


class OutdatedDocumentVersionError(Exception):
    """Onay, metnin güncel olmayan bir sürümüne verilmek istendi."""


class RequiredConsentCannotBeRevokedError(Exception):
    """Zorunlu onay geri alınamaz. Onu istemeyen kullanıcı hesabını siler."""


class InvalidConsentListError(Exception):
    """Listedeki bir tür sorulmuyor ya da listede ikinci kez geçiyor."""

    def __init__(self, index: int) -> None:
        super().__init__("consent type is not asked or is repeated")
        self.index = index


def consent_states(
    policy: ConsentPolicy, records: Iterable[ConsentRecord]
) -> tuple[ConsentState, ...]:
    """Sorulan her metin için kullanıcının en son kararını bulur."""
    latest: dict[ConsentType, ConsentRecord] = {}
    for record in sorted(records, key=lambda record: record.decided_at):
        latest[record.decision.consent_type] = record
    return tuple(
        ConsentState(document, document in policy.required, latest.get(document.consent_type))
        for document in policy.required + policy.optional
    )


def signup_decisions(
    policy: ConsentPolicy, approved: Iterable[ConsentDocument]
) -> tuple[ConsentDecision, ...]:
    """Kayıt formunda işaretlenen metinlerden kaydedilecek olanlar.

    Güncel olmayan sürüme verilen onay sayılmaz, o metni onay ekranı yeniden sorar.
    """
    asked = policy.required + policy.optional
    return tuple(
        ConsentDecision(document.consent_type, document.version, granted=True)
        for document in approved
        if document in asked
    )


def granted_required(states: Iterable[ConsentState]) -> frozenset[str]:
    """Verilmiş zorunlu onaylar, token'daki yazılışıyla. Eski sürüme verilmiş onay da sayılır.

    Sürümün yeterli olup olmadığına token'ı okuyan servis bakar.
    """
    return frozenset(
        f"{state.document.consent_type}:{state.latest.decision.document_version}"
        for state in states
        if state.required and state.latest is not None and state.latest.decision.granted
    )


def decisions_to_save(
    policy: ConsentPolicy,
    records: Iterable[ConsentRecord],
    decisions: Iterable[ConsentDecision],
) -> tuple[ConsentDecision, ...]:
    """Gönderilen kararları denetler ve kaydedilecek hallerini döner. Biri geçersizse hata."""
    asked = {document.consent_type: document for document in policy.required + policy.optional}
    approved = {r.decision.consent_type: r.decision for r in records if r.decision.granted}
    accepted: list[ConsentDecision] = []
    for index, decision in enumerate(decisions):
        # Kabul edilen tür listeden düşer, ikinci kez gelirse bulunamaz.
        document = asked.pop(decision.consent_type, None)
        if document is None:
            raise InvalidConsentListError(index)
        if decision.granted:
            if decision.document_version != document.version:
                raise OutdatedDocumentVersionError
            accepted.append(decision)
            continue
        if document in policy.required:
            raise RequiredConsentCannotBeRevokedError
        # Kanıt kaydına uydurma sürüm girmesin: son onaylanan sürüm, yoksa güncel sürüm yazılır.
        previous = approved.get(decision.consent_type)
        version = previous.document_version if previous else document.version
        accepted.append(replace(decision, document_version=version))
    return tuple(accepted)
