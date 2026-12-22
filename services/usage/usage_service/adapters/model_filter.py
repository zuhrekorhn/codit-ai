"""Raporlardan ve listeden bazı modelleri çıkaran koşul."""

import uuid
from collections.abc import Collection
from typing import Any

from sqlalchemy import ColumnElement, or_


def not_of(model_id: ColumnElement[Any], without: Collection[uuid.UUID]) -> ColumnElement[bool]:
    # SQL'de NULL NOT IN (...) doğru sayılmaz, modelsiz kayıtlar ayrıca yazılmasa düşerdi.
    return or_(model_id.is_(None), model_id.not_in(without))
