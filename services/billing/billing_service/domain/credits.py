"""Bir çalışma alanının kredisi: hangi kredi kullanılabilir, hangisi önce harcanır.

Kurallar contracts/openapi/billing.yaml'ın başında. Hesap yalnızca verilen kredilere ve
rezervlere bakar. Hangilerinin hesaba gireceğini (ör. süresi dolanlar) çağıran seçer.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

CreditSource = Literal["trial", "adjustment", "subscription", "pack"]

# Kredinin binde biri. 500 kredi.
WELCOME_MILLICREDITS = 500_000
# 1 milikredi kaç mikro-cent.
MILLICREDIT_COST = 100


def to_millicredits(cost: int) -> int:
    """Maliyeti (USD mikro-cent) milikrediye yukarı yuvarlayarak çevirir."""
    return -(-cost // MILLICREDIT_COST)


class GrantNotFoundError(Exception):
    """Bu kimlikte bir kredi girişi yok."""


class GrantNotRevocableError(Exception):
    """Satın alınan kredi geri alınamaz, iadesi ödemeyle birlikte yapılır."""


class NothingToRevokeError(Exception):
    """Krediden geri alınabilecek bir şey kalmamış."""


class WorkspaceClosedError(Exception):
    """Çalışma alanının sahibi hesabını silmiş."""


@dataclass(frozen=True)
class Grant:
    """Bir kredi girişinin kalanı."""

    id: uuid.UUID
    source: CreditSource
    remaining: int
    granted_at: datetime
    expires_at: datetime | None


@dataclass(frozen=True)
class Hold:
    """Süren bir cevap için ayrılan kredi."""

    id: uuid.UUID
    is_free: bool
    amount: int


@dataclass(frozen=True)
class Settlement:
    """Biten cevabın hangi krediden ne kadar düştüğü. uncovered platforma kalan farktır."""

    spent: tuple[tuple[uuid.UUID, int], ...]
    uncovered: int

    @property
    def total(self) -> int:
        return sum(amount for _, amount in self.spent)


@dataclass(frozen=True)
class Credits:
    grants: tuple[Grant, ...] = ()
    holds: tuple[Hold, ...] = ()

    @property
    def available(self) -> int:
        """Yeni bir mesajda kullanılabilecek kredi."""
        return max(0, sum(grant.remaining for grant in self.grants) - self.reserved)

    @property
    def available_paid(self) -> int:
        """Kullanılabilir kredinin hoş geldin kredisi dışındaki kısmı.

        Ücretsiz mesajın rezervi önce hoş geldin kredisinden karşılanır, yalnızca onu aşan
        kısmı buradan düşer.
        """
        welcome = sum(grant.remaining for grant in self.grants if grant.source == "trial")
        paid = sum(grant.remaining for grant in self.grants) - welcome
        free_holds = sum(hold.amount for hold in self.holds if hold.is_free)
        paid_holds = self.reserved - free_holds
        return max(0, paid - paid_holds - max(0, free_holds - welcome))

    @property
    def reserved(self) -> int:
        return sum(hold.amount for hold in self.holds)

    def revocable(self, grant_id: uuid.UUID) -> int:
        """Bu krediden geri alınabilecek tutar. Açık rezervlere ayrılan kısma dokunulmaz."""
        for grant in self.grants:
            if grant.id == grant_id:
                limit = self.available if grant.source == "trial" else self.available_paid
                return min(grant.remaining, limit)
        return 0

    def settle(self, cost: int, *, is_free: bool, as_of: datetime) -> Settlement:
        """Biten cevabın maliyetini (milikredi) kredilere böler.

        Cevabın kendi rezervi holds'ta olmamalı, yoksa ayırdığı kredi başkasınınmış gibi korunur.
        grants'ta cevap başladığında geçerli olup sonra süresi dolan krediler de durur.
        """

        def order(grant: Grant) -> tuple[bool, bool, tuple[bool, datetime, uuid.UUID]]:
            # Süresi dolan krediyi yalnızca bu cevap kullanabilir. Sona kalsaydı cevap, başka
            # cevaplara ayrılan krediyi harcardı.
            is_alive = grant.expires_at is None or grant.expires_at > as_of
            return is_alive, (grant.source == "trial") != is_free, _spending_order(grant)

        need, paid_left = min(cost, self.available), self.available_paid
        spent = []
        for grant in sorted(self.grants, key=order):
            amount = min(grant.remaining, need)
            if not is_free and grant.source != "trial":
                # Başka ücretli cevaplara ayrılan krediye dokunulmaz.
                amount = min(amount, paid_left)
                paid_left -= amount
            if amount > 0:
                spent.append((grant.id, amount))
                need -= amount
        return Settlement(tuple(spent), cost - sum(amount for _, amount in spent))

    @property
    def next_to_expire(self) -> Grant | None:
        """Süresi en erken dolacak kredi. Süreli kredi yoksa None."""
        expiring = [g for g in self.grants if g.expires_at is not None and g.remaining > 0]
        return min(expiring, key=_spending_order, default=None)


def _spending_order(grant: Grant) -> tuple[bool, datetime, uuid.UUID]:
    """Süresi en erken dolan önce, süresiz olan sonda."""
    return grant.expires_at is None, grant.expires_at or grant.granted_at, grant.id
