"""Olaydaki key_costs listesi (contracts/events/README.md, Maliyet notları)."""

import uuid
from typing import Annotated

from pydantic import BaseModel, Field

from usage_service.domain.usage_record import KeyCost


class _KeyCost(BaseModel):
    key_id: uuid.UUID
    cost: Annotated[int, Field(ge=0, strict=True)]


class KeyCostFields(BaseModel):
    """Alan isteğe bağlıdır, anahtar bilinmiyorsa olayda yoktur."""

    key_costs: tuple[_KeyCost, ...] = ()

    def split(self) -> tuple[KeyCost, ...]:
        return tuple(KeyCost(item.key_id, item.cost) for item in self.key_costs)
