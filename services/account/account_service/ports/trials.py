"""Ücretsiz denemenin dış dünyası: kayıtlar, misafir token'ı, hash ve bot kontrolü."""

import uuid
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Protocol

from account_service.domain.trial import TrialMessage, TrialSession, TrialUsage, Visitor


class TrialLedger(Protocol):
    """Kullanılan ücretsiz mesajlar. Açıkken başka hiçbir istek hak kullanamaz."""

    async def session(self, session_id: uuid.UUID) -> TrialSession | None: ...

    async def message(self, message_id: uuid.UUID) -> TrialMessage | None: ...

    async def retries(self, message_id: uuid.UUID) -> int:
        """Mesaj kaç kez yeniden denenmiş?"""
        ...

    async def usage(self, visitor: Visitor, since: datetime) -> TrialUsage: ...

    async def add(self, message: TrialMessage, now: datetime) -> None: ...


class TrialClaims(Protocol):
    """Oturumun hesaba bağlanması. Gerçek hali adapters/trials.py'de."""

    async def claim(self, session_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """Oturumu hesaba bağlar. Zaten bu hesaba bağlıysa da True döner.

        Oturum başka bir hesaba bağlıysa ya da yoksa hiçbir şey yazmaz ve False döner.
        """
        ...


class TrialTokenReader(Protocol):
    """Gerçek hali adapters/trial_tokens.py'de."""

    def read(self, token: str) -> uuid.UUID | None:
        """Token'daki oturumun kimliği. İmza tutmuyorsa ya da süre dolmuşsa None döner."""
        ...


class TrialSessions(Protocol):
    """Deneme oturumları. Gerçek hali adapters/trials.py'de (PostgreSQL)."""

    async def add(self, session_id: uuid.UUID, visitor: Visitor, now: datetime) -> None: ...

    async def find(self, session_id: uuid.UUID) -> TrialSession | None: ...

    def ledger(self) -> AbstractAsyncContextManager[TrialLedger]:
        """Saymak ve yazmak için tek transaction. Hata çıkarsa hiçbir şey yazılmaz."""
        ...

    async def usage(self, visitor: Visitor, since: datetime) -> TrialUsage:
        """since'ten beri kullanılan ücretsiz mesajlar. Yeniden denemeler sayılmaz."""
        ...


class TrialTokens(Protocol):
    """İmzalı misafir token'ı. Gerçek hali adapters/trial_tokens.py'de."""

    def issue(self, session_id: uuid.UUID, issued_at: datetime, expires_at: datetime) -> str: ...


class VisitorHasher(Protocol):
    """Gerçek hali adapters/visitor_hash.py'de."""

    def visitor(self, ip: str, device_id: uuid.UUID) -> Visitor: ...


class BotCheck(Protocol):
    """Gerçek hali adapters/turnstile.py'de (Cloudflare Turnstile)."""

    async def passes(self, answer: str) -> bool:
        """Tarayıcıdaki kontrolün cevabı geçerli mi? Her cevap bir kez geçer."""
        ...
