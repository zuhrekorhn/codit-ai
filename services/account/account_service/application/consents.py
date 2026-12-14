"""Kullanım senaryoları: onayların durumunu okur ve yeni kararları kaydeder."""

import uuid
from collections.abc import Iterable

from account_service.domain.consent import (
    ConsentDecision,
    ConsentPolicy,
    ConsentState,
    consent_states,
    decisions_to_save,
)
from account_service.ports.consents import ConsentRepository


class ListConsents:
    def __init__(self, consents: ConsentRepository, policy: ConsentPolicy) -> None:
        self._consents = consents
        self._policy = policy

    async def __call__(self, user_id: uuid.UUID) -> tuple[ConsentState, ...]:
        return consent_states(self._policy, await self._consents.latest(user_id))


class RecordConsents:
    def __init__(self, consents: ConsentRepository, policy: ConsentPolicy) -> None:
        self._consents = consents
        self._policy = policy

    async def __call__(
        self, user_id: uuid.UUID, decisions: Iterable[ConsentDecision]
    ) -> tuple[ConsentState, ...]:
        """Kararları kaydeder ve sorulan bütün onayların yeni durumunu döner."""
        records = await self._consents.latest(user_id)
        await self._consents.add(user_id, decisions_to_save(self._policy, records, decisions))
        return consent_states(self._policy, await self._consents.latest(user_id))
