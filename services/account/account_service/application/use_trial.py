"""Kullanım senaryosu: misafirin ücretsiz mesaj hakkını kullanır.

chat bunu mesajı modele göndermeden önce çağırır (POST /internal/trial-sessions/{id}/consume).
"""

import uuid
from collections.abc import Callable
from datetime import datetime

from account_service.domain.trial import (
    MAX_RETRIES,
    MessageIdConflictError,
    TrialClosedError,
    TrialExhaustedError,
    TrialMessage,
    TrialSessionClaimedError,
    TrialSessionNotFoundError,
    can_retry,
    day_start,
    messages_remaining,
)
from account_service.ports.trial_settings import TrialSettingsReader
from account_service.ports.trials import TrialLedger, TrialSessions


class UseTrialMessage:
    def __init__(
        self,
        sessions: TrialSessions,
        *,
        settings: TrialSettingsReader,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._settings = settings
        self._clock = clock

    async def __call__(self, message: TrialMessage) -> int:
        """Hakkı kullanır, bugün kaç hak kaldığını döner. Aynı mesaj ikinci kez hak düşürmez."""
        settings = await self._settings.read()
        if not settings.is_open:
            raise TrialClosedError
        now = self._clock()
        async with self._sessions.ledger() as ledger:
            session = await ledger.session(message.session_id)
            if session is None:
                raise TrialSessionNotFoundError
            known = await ledger.message(message.message_id)
            if known is not None and known.session_id != message.session_id:
                raise MessageIdConflictError
            if known is None and session.user_id is not None:
                raise TrialSessionClaimedError
            usage = await ledger.usage(session.visitor, day_start(now))
            left = messages_remaining(settings.limits, usage)
            if known is not None:
                return left
            if message.retry_of is not None:
                await _check_retry(ledger, message.session_id, message.retry_of)
                if not can_retry(settings.limits, usage):
                    raise TrialExhaustedError
            elif left == 0:
                raise TrialExhaustedError
            else:
                left -= 1
            await ledger.add(message, now)
            return left


async def _check_retry(ledger: TrialLedger, session_id: uuid.UUID, retry_of: uuid.UUID) -> None:
    """Yalnızca bu oturumda hak kullanmış bir mesaj, sınırlı sayıda yeniden denenir."""
    original = await ledger.message(retry_of)
    if original is None or original.session_id != session_id or original.retry_of is not None:
        raise TrialSessionNotFoundError
    if await ledger.retries(retry_of) >= MAX_RETRIES:
        raise TrialExhaustedError
