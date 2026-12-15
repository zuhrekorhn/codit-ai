"""Kullanım senaryoları: onayların durumunu okur ve yeni kararları kaydeder."""

import uuid
from collections.abc import Iterable

from account_service.domain.consent import (
    ConsentDecision,
    ConsentPolicy,
    ConsentState,
    consent_states,
    decisions_to_save,
    granted_required,
    signup_decisions,
)
from account_service.domain.profile import AssignedIds, TokenClaims
from account_service.ports.consents import ConsentRepository
from account_service.ports.identities import IdentityProvider, SignupForm


class ListConsents:
    def __init__(self, consents: ConsentRepository, policy: ConsentPolicy) -> None:
        self._consents = consents
        self._policy = policy

    async def __call__(self, user_id: uuid.UUID) -> tuple[ConsentState, ...]:
        return consent_states(self._policy, await self._consents.latest(user_id))


class ImportSignupConsents:
    """Üye olurken verilen onayları giriş sisteminden alıp kaydeder."""

    def __init__(
        self, consents: ConsentRepository, policy: ConsentPolicy, signup_form: SignupForm
    ) -> None:
        self._consents = consents
        self._policy = policy
        self._signup_form = signup_form

    async def __call__(self, subject: str, user_id: uuid.UUID) -> tuple[ConsentState, ...]:
        """Onayların son durumunu döner. Kullanıcı bir kez karar verdiyse forma bakılmaz.

        Yoksa sonradan geri aldığı bir izin her girişte yeniden verilmiş olurdu.
        """
        records = await self._consents.latest(user_id)
        if not records:
            approved = await self._signup_form.approved_documents(subject)
            if decisions := signup_decisions(self._policy, approved):
                await self._consents.add(user_id, decisions)
                records = await self._consents.latest(user_id)
        return consent_states(self._policy, records)


class RecordConsents:
    def __init__(
        self, consents: ConsentRepository, policy: ConsentPolicy, identities: IdentityProvider
    ) -> None:
        self._consents = consents
        self._policy = policy
        self._identities = identities

    async def __call__(
        self,
        subject: str,
        ids: AssignedIds,
        decisions: Iterable[ConsentDecision],
        token: TokenClaims | None = None,
    ) -> tuple[ConsentState, ...]:
        """Kararları kaydeder ve sorulan bütün onayların yeni durumunu döner.

        token: kişinin token'ında şu an yazanlar. Zorunlu onaylar ondan farklıysa Keycloak'a
        yazılır. Yazılamazsa hata çıkar ama onay kayıtlı kalır, POST /v1/me yeniden dener.
        """
        records = await self._consents.latest(ids.user_id)
        accepted = decisions_to_save(self._policy, records, decisions)
        await self._consents.add(ids.user_id, accepted)
        states = consent_states(self._policy, await self._consents.latest(ids.user_id))
        claims = TokenClaims(ids, granted_required(states))
        if token != claims:
            await self._identities.save_claims(subject, claims)
        return states
