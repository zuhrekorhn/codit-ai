"""Yöneticinin elle verdiği kredi."""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime

from billing_service.domain.credit_rate import CreditsPerUsd


class ExpiryInPastError(Exception):
    """Kredinin son kullanma zamanı geçmiş."""


class IdempotencyKeyReusedError(Exception):
    """Aynı anahtar daha önce başka bir istekle gelmiş."""


@dataclass(frozen=True)
class Actor:
    """İşlemi yapan yönetici."""

    user_id: uuid.UUID
    roles: Collection[str]


@dataclass(frozen=True)
class RequestKey:
    """İsteğin tekrar mı geldiğini gösterir: istemcinin anahtarı ve isteğin özeti."""

    key: uuid.UUID
    request_hash: bytes


@dataclass(frozen=True)
class NewCredit:
    workspace_id: uuid.UUID
    amount_millicredits: int
    # Yöneticinin ekranındaki oran. Miktarın hangi oranla yazıldığını söyler.
    credits_per_usd: CreditsPerUsd
    note: str
    expires_at: datetime | None
