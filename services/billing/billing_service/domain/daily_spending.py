"""Günlük harcama freni: sitenin bir günde harcadığı ve harcamak üzere ayırdığı tutar.

Kurallar contracts/openapi/billing.yaml'ın başında. Tutarlar USD mikro-cent.
"""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class SpendingChange:
    """Bir işin günün sayacına etkisi. reserved ve spent eksi de olabilir."""

    day: date
    is_free: bool
    is_guest: bool
    reserved: int = 0
    spent: int = 0
