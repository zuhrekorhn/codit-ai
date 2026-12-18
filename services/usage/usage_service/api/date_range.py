"""from ve to parametreleri. Bütün raporlarda aynı (contracts/openapi/usage.yaml)."""

import datetime
from typing import Annotated

from codit_platform.problems import ProblemError
from fastapi import Depends, Query

from usage_service.domain.date_range import DateRange, InvalidDateRangeError


def _date_range(
    first: Annotated[datetime.date, Query(alias="from")],
    last: Annotated[datetime.date, Query(alias="to")],
) -> DateRange:
    try:
        return DateRange(first, last)
    except InvalidDateRangeError:
        errors = [{"field": "from", "code": "invalid"}]
        raise ProblemError(422, "validation_failed", extra={"errors": errors}) from None


ChosenDays = Annotated[DateRange, Depends(_date_range)]
