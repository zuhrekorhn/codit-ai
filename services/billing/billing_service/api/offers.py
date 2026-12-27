"""Plan ve ek paket uçlarının ortak alanları ve hataları."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Literal

from codit_platform.problems import ProblemError
from pydantic import BaseModel, Field, StringConstraints

from billing_service.domain.credit_rate import CreditRateChangedError
from billing_service.domain.offer import (
    OfferChangedError,
    OfferLosesMoneyError,
    OfferNameTakenError,
    OfferNotFoundError,
)

CONFLICT: dict[int | str, dict[str, Any]] = {
    409: {"description": "Ad kullanılıyor ya da kayıt veya kredi oranı o sırada değişmiş."}
}
NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Kayıt yok."}}

# strict: 1.0 ya da "1" sayı sayılmaz. İkisi de en fazla 1.000 dolarlık.
Price = Annotated[int, Field(strict=True, ge=1, le=100_000, json_schema_extra={"format": "int64"})]
Millicredits = Annotated[
    int, Field(strict=True, ge=1, le=1_000_000_000, json_schema_extra={"format": "int64"})
]


class OfferContentBody(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    price_usd_cents: Price
    millicredits: Millicredits
    is_active: Annotated[bool, Field(strict=True)]


@contextmanager
def problems(kind: Literal["plan", "credit_pack"]) -> Iterator[None]:
    try:
        yield
    except OfferNotFoundError:
        raise ProblemError(404, "not_found") from None
    except OfferChangedError:
        raise ProblemError(409, f"{kind}_changed") from None
    except OfferNameTakenError:
        raise ProblemError(409, f"{kind}_name_taken") from None
    except CreditRateChangedError:
        raise ProblemError(409, "credit_rate_changed") from None
    except OfferLosesMoneyError:
        raise ProblemError(422, "credits_exceed_price") from None
