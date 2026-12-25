"""Anahtarlara bölünmüş tutarın olaydaki hali (contracts/events/README.md, Maliyet notları)."""

from collections.abc import Sequence
from typing import Any

from chat_service.domain.completion import KeyCost


def key_costs_field(costs: Sequence[KeyCost]) -> dict[str, Any]:
    """Anahtar bilinmiyorsa alan olaya hiç yazılmaz."""
    if not costs:
        return {}
    return {"key_costs": [{"key_id": str(item.key_id), "cost": item.cost} for item in costs]}
