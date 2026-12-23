"""Yönetici denemelerinin ve kontrollerin dökümü: hangi işe ne harcandı."""

from dataclasses import dataclass
from datetime import datetime

from usage_service.domain.usage_request import Origin


@dataclass(frozen=True, kw_only=True)
class TrialUsage:
    """Bir işin toplamı. Ölçüm betiklerinde her ölçümün satırı ayrıdır. Tutar USD mikro-cent."""

    origin: Origin
    run_name: str | None
    request_count: int
    failed_count: int
    unknown_cost_count: int
    input_tokens: int
    output_tokens: int
    total_cost: int
    first_at: datetime
    last_at: datetime
