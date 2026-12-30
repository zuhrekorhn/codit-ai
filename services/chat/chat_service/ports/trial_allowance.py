"""Misafirin ücretsiz mesaj hakkı. Gerçek hali adapters/account_trials.py'de."""

import uuid
from typing import Protocol

from chat_service.domain.owner import Guest


class TrialClosedError(Exception):
    """Üye olmadan yazmak kapatılmış."""


class TrialExhaustedError(Exception):
    """Misafirin bugünlük ücretsiz hakkı kalmadı."""


class TrialSessionClaimedError(Exception):
    """Deneme oturumu bir hesaba bağlanmış. Misafir artık üye olarak yazmalı."""


class TrialSessionNotFoundError(Exception):
    """account bu deneme oturumunu tanımıyor, ör. süresi dolduğu için silinmiş."""


class TrialTokens(Protocol):
    async def read(self, token: str) -> Guest | None:
        """Token geçerliyse misafiri, değilse None döner."""
        ...


class TrialAllowance(Protocol):
    async def use(self, guest: Guest, request_id: uuid.UUID, *, retry_of: uuid.UUID | None) -> None:
        """Bir ücretsiz hak kullanır. Aynı request_id ile yeniden çağrılırsa ikinci hak düşmez.

        retry_of hata veren ilk sorudur, verilirse yeni hak düşmez. Yukarıdaki hatalardan birini
        verebilir.
        """
        ...
