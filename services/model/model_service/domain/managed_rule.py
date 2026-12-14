"""Admin'in yönettiği yönlendirme kuralı (services/model/SCHEMA.md, tbl_routing_rules)."""

import uuid
from dataclasses import dataclass
from datetime import datetime

# Kuralı olmayan görev türleri default'a, misafir mesajları trial'a düşer.
REQUIRED_RULES = frozenset({"default", "trial"})


class RuleNotFoundError(Exception):
    """Bu görev türünün kuralı yok."""


class RuleRequiredError(Exception):
    """default ve trial kuralları silinemez, yalnızca değiştirilebilir."""


@dataclass(frozen=True)
class ManagedRule:
    task_type: str
    primary_model_id: uuid.UUID
    fallback_model_id: uuid.UUID | None
    updated_by: uuid.UUID
    updated_at: datetime


def check_deletable(task_type: str) -> None:
    if task_type in REQUIRED_RULES:
        raise RuleRequiredError
