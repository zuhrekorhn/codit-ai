"""Olay içeriğinin sözleşmeye uyup uymadığının kontrolü."""

import logging

from codit_platform.consumer import Event, PermanentEventError
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)


def parse_payload[T: BaseModel](model: type[T], event: Event) -> T:
    """Sözleşmeye uymayan içerik tekrar denenince düzelmez, olay DLQ'ya gider."""
    try:
        return model.model_validate(event.payload)
    except ValidationError as error:
        # Yalnızca alan adları yazılır, değerleri değil.
        fields = [".".join(str(part) for part in item["loc"]) for item in error.errors()]
        logger.error(
            "billing.invalid_payload", extra={"event_id": str(event.event_id), "fields": fields}
        )
        raise PermanentEventError("payload does not match the contract") from None
