"""Kullanım senaryosu: ziyaretçiye deneme oturumu açar (POST /v1/trial-sessions)."""

import uuid
from collections.abc import Callable
from datetime import datetime

from account_service.domain.trial import (
    TRIAL_SESSIONS_KEPT_FOR,
    BotCheckFailedError,
    OpenedTrial,
    TrialClosedError,
    TrialLimits,
    day_start,
    messages_remaining,
)
from account_service.ports.trials import BotCheck, TrialSessions, TrialTokens, VisitorHasher


class OpenTrial:
    def __init__(
        self,
        sessions: TrialSessions,
        tokens: TrialTokens,
        hasher: VisitorHasher,
        bot_check: BotCheck,
        *,
        limits: TrialLimits,
        is_open: bool,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._tokens = tokens
        self._hasher = hasher
        self._bot_check = bot_check
        self._limits = limits
        self._is_open = is_open
        self._clock = clock

    async def __call__(self, *, answer: str, ip: str, device_id: uuid.UUID) -> OpenedTrial:
        """answer: tarayıcıdaki bot kontrolünün cevabı."""
        if not self._is_open:
            raise TrialClosedError
        if not await self._bot_check.passes(answer):
            raise BotCheckFailedError
        now = self._clock()
        visitor = self._hasher.visitor(ip, device_id)
        session_id, expires_at = uuid.uuid4(), now + TRIAL_SESSIONS_KEPT_FOR
        await self._sessions.add(session_id, visitor, now)
        # Hak bitmiş olsa da oturum açılır. Arayüz buna bakıp kayıt ekranını gösterir.
        usage = await self._sessions.usage(visitor, day_start(now))
        token = self._tokens.issue(session_id, now, expires_at)
        return OpenedTrial(session_id, token, expires_at, messages_remaining(self._limits, usage))
