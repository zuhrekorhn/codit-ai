"""Günlük harcama freni: sitenin bir günde harcadığı ve harcamak üzere ayırdığı tutar.

Kurallar contracts/openapi/billing.yaml'ın başında. Tutarlar USD mikro-cent.
"""

import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

SPENDING_TIMEZONE = ZoneInfo("Europe/Istanbul")
# Yalnızca ayrılan tutarlar yüzünden yer yoksa bir cevap bitince açılır.
BUSY_RETRY_SECONDS = 30

RefusalCode = Literal[
    "daily_spending_limit_reached",
    "free_daily_limit_reached",
    "free_workspace_limit_reached",
    "free_message_too_expensive",
    "spending_capacity_busy",
]


def spending_day(moment: datetime) -> date:
    """İşin günlük frende sayıldığı gün."""
    return moment.astimezone(SPENDING_TIMEZONE).date()


class SpendingRefusedError(Exception):
    """Frende yer yok. available_cost, bu tutarda bir cevap isteğinin geçebileceğini söyler."""

    def __init__(
        self, code: RefusalCode, *, retry_after: int | None, available_cost: int | None
    ) -> None:
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after
        self.available_cost = available_cost


@dataclass(frozen=True)
class SpendingChange:
    """Bir işin günün sayacına etkisi. reserved ve spent eksi de olabilir."""

    day: date
    is_free: bool
    is_guest: bool
    reserved: int = 0
    spent: int = 0


class LimitOrderError(Exception):
    """Dar sınır geniş olanı aşıyor. field, aşan sınırın adıdır."""

    def __init__(self, field: Literal["free", "free_workspace"]) -> None:
        super().__init__(field)
        self.field = field


@dataclass(frozen=True)
class SpendingLimits:
    """Günlük sınırlar: bütün site, ücretsiz kullanım ve bir çalışma alanının ücretsiz kullanımı."""

    total: int
    free: int
    free_workspace: int

    def check_order(self) -> None:
        if self.free > self.total:
            raise LimitOrderError("free")
        if self.free_workspace > self.free:
            raise LimitOrderError("free_workspace")


@dataclass(frozen=True)
class Usage:
    """Bir sınırdan bugün harcanan ve sürmekte olan işler için ayrılan."""

    spent: int
    reserved: int

    def is_full(self, limit: int, needed: int = 0) -> bool:
        """Süren işler bitse de yer açılmayacak. Sınır 0 ise bedava iş de geçmez."""
        return self.spent >= limit or self.spent + needed > limit


@dataclass(frozen=True)
class DayStatus:
    """Bir günün sınırları ve ne kadarının dolduğu."""

    day: date
    limits: SpendingLimits
    total: Usage
    free: Usage
    free_guest_spent: int

    @property
    def is_total_full(self) -> bool:
        return self.total.is_full(self.limits.total)

    @property
    def is_free_full(self) -> bool:
        return self.free.is_full(self.limits.free)


@dataclass(frozen=True)
class FreeAllowance:
    """Üyenin ücretsiz mesaj hakkı: çalışma alanının bugünkü ücretsiz kullanımı ve kredisi."""

    usage: Usage
    limit: int
    # Kullanılabilir kredinin tamamının ve ücretli kısmının karşıladığı maliyet.
    available: int
    available_paid: int

    @property
    def affordable(self) -> int:
        """Bu tutarı aşmayan bir cevap ya ücretli sayılır ya da alanın sınırlarına takılmaz."""
        if self.usage.spent >= self.limit:
            return self.available_paid
        return max(self.available_paid, min(self.available, self.limit))

    def check(self, needed: int, moment: datetime) -> None:
        """Alanın sınırı dolduysa ya da tek cevap sınırdan büyükse SpendingRefusedError verir.

        Alan yalnızca süren işler yüzünden doluysa vermez, önce sitenin sınırlarına bakılır.
        """
        if self.usage.spent >= self.limit:
            raise SpendingRefusedError(
                "free_workspace_limit_reached",
                retry_after=seconds_to_next_day(moment),
                available_cost=self.affordable,
            )
        if needed > self.limit:
            # Yarın da geçmez, bu yüzden bekleme süresi yoktur.
            raise SpendingRefusedError(
                "free_message_too_expensive", retry_after=None, available_cost=self.affordable
            )

    @property
    def is_busy(self) -> bool:
        return self.usage.spent + self.usage.reserved >= self.limit


def refusal(
    *,
    total: Usage,
    free: Usage | None,
    limits: SpendingLimits,
    needed: int,
    moment: datetime,
    allowance: FreeAllowance | None,
) -> SpendingRefusedError:
    """Yer ayrılamadıysa nedeni. free yalnızca ücretsiz mesajda, allowance yalnızca üyede doludur.

    Beklemekle açılmayacak sınır önce söylenir. Üye ücretsiz sınıra takıldıysa ücretli kredisi
    kadar kısa bir cevap isteyebilir.
    """
    tomorrow = seconds_to_next_day(moment)
    paid = None if allowance is None else allowance.available_paid
    if free is not None and free.is_full(limits.free, needed):
        return SpendingRefusedError(
            "free_daily_limit_reached", retry_after=tomorrow, available_cost=paid
        )
    if total.is_full(limits.total, needed):
        return SpendingRefusedError(
            "daily_spending_limit_reached", retry_after=tomorrow, available_cost=None
        )
    blocked_by_free = (allowance is not None and allowance.is_busy) or (
        free is not None and free.spent + free.reserved + needed > limits.free
    )
    return SpendingRefusedError(
        "spending_capacity_busy",
        retry_after=BUSY_RETRY_SECONDS,
        available_cost=paid if blocked_by_free else None,
    )


def day_end(day: date) -> datetime:
    """Sayacın sıfırlandığı an: İstanbul'da gece yarısı."""
    return datetime.combine(day + timedelta(days=1), time(), SPENDING_TIMEZONE)


def seconds_to_next_day(moment: datetime) -> int:
    return max(1, math.ceil((day_end(spending_day(moment)) - moment).total_seconds()))
