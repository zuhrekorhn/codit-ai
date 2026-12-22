"""/v1/admin/models/{model_id}/prices uçları. Sözleşmesi contracts/openapi/model.yaml."""

import dataclasses
import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Self

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator

from model_service.api.admin_common import NOT_FOUND, CurrentActor, problems
from model_service.application.manage_prices import ManagePrices
from model_service.domain.managed_model import Price, PriceAmounts, PriceUnit
from model_service.domain.price_history import LATEST_START, PriceState

EXISTS: dict[int | str, dict[str, Any]] = {409: {"description": "Aynı anda başlayan fiyat var."}}
NO_PRICE: dict[int | str, dict[str, Any]] = {404: {"description": "Modelin böyle bir fiyatı yok."}}
EFFECTIVE: dict[int | str, dict[str, Any]] = {409: {"description": "Fiyat başlamış."}}

# Üst sınır sütunun sınırıdır (bigint). strict: 1.0 ya da "1" sayı sayılmaz.
Amount = Annotated[
    int, Field(strict=True, ge=0, le=2**63 - 1, json_schema_extra={"format": "int64"})
]
# Token sayısı. Sütunu integer.
Tokens = Annotated[int, Field(strict=True, ge=1, le=2**31 - 1)]


class PriceAmountsBody(BaseModel):
    input_per_mtok: Amount | None
    output_per_mtok: Amount | None
    cache_read_per_mtok: Amount | None
    cache_write_per_mtok: Amount | None
    unit: PriceUnit | None
    unit_price: Amount | None
    long_above_tokens: Tokens | None = None
    long_input_per_mtok: Amount | None = None
    long_output_per_mtok: Amount | None = None
    long_cache_read_per_mtok: Amount | None = None
    long_cache_write_per_mtok: Amount | None = None
    web_search_per_call: Amount | None = None


class PriceBody(PriceAmountsBody):
    id: uuid.UUID
    model_id: uuid.UUID
    valid_from: datetime
    state: PriceState
    created_by: uuid.UUID
    created_at: datetime

    @classmethod
    def of(cls, price: Price, state: PriceState) -> Self:
        return cls(
            **dataclasses.asdict(price.amounts),
            id=price.id,
            model_id=price.model_id,
            valid_from=price.valid_from,
            state=state,
            created_by=price.created_by,
            created_at=price.created_at,
        )


class NewPriceBody(PriceAmountsBody):
    @model_validator(mode="after")
    def _token_or_unit(self) -> Self:
        token = (self.input_per_mtok, self.output_per_mtok)
        cache = (self.cache_read_per_mtok, self.cache_write_per_mtok)
        unit = (self.unit, self.unit_price)
        is_token = None not in token and unit == (None, None)
        is_unit = (
            None not in unit and token == cache == (None, None) and self.web_search_per_call is None
        )
        if not (is_token or is_unit):
            raise ValueError("either token prices or a unit price must be set")
        return self

    @model_validator(mode="after")
    def _whole_long_input(self) -> Self:
        required = (self.long_above_tokens, self.long_input_per_mtok, self.long_output_per_mtok)
        cache = (self.long_cache_read_per_mtok, self.long_cache_write_per_mtok)
        is_empty = {*required, *cache} == {None}
        is_whole = self.unit is None and None not in required
        if not (is_empty or is_whole):
            raise ValueError("long input prices must be set together, only with token prices")
        return self


class AddPriceBody(NewPriceBody):
    # Gönderilmezse None kalır. Tür None kabul etmez, çünkü null göndermek sözleşmeye göre hatadır.
    valid_from: AwareDatetime = None  # type: ignore[assignment]

    @field_validator("valid_from", mode="before")
    @classmethod
    def _is_iso_date(cls, value: object) -> object:
        # Pydantic sayıyı da tarih sayar (1970'ten beri geçen saniye), sözleşme ISO yazısı ister.
        if not isinstance(value, str) or not re.match(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("valid_from must be an ISO 8601 date-time")
        return value

    @field_validator("valid_from")
    @classmethod
    def _not_too_late(cls, value: datetime) -> datetime:
        if value >= LATEST_START:
            raise ValueError("valid_from is too far in the future")
        return value

    def amounts(self) -> PriceAmounts:
        return PriceAmounts(**self.model_dump(exclude={"valid_from"}))


class PriceListBody(BaseModel):
    items: list[PriceBody]


def admin_prices_router(prices: ManagePrices) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/models/{model_id}/prices",
        tags=["admin"],
        dependencies=[Depends(current_admin)],
    )

    @router.get("", operation_id="adminListPrices", responses=NOT_FOUND)
    async def list_prices(model_id: uuid.UUID) -> PriceListBody:
        with problems():
            found = await prices.history(model_id)
        return PriceListBody(items=[PriceBody.of(price, state) for price, state in found])

    @router.post("", operation_id="adminAddPrice", status_code=201, responses=NOT_FOUND | EXISTS)
    async def add_price(actor: CurrentActor, model_id: uuid.UUID, body: AddPriceBody) -> PriceBody:
        with problems():
            price = await prices.add(actor, model_id, body.amounts(), body.valid_from)
        # Fiyat en erken bir dakika sonra başlar, yani henüz başlamamıştır.
        return PriceBody.of(price, "scheduled")

    @router.delete(
        "/{price_id}",
        operation_id="adminDeletePrice",
        status_code=204,
        responses=NO_PRICE | EFFECTIVE,
    )
    async def delete_price(actor: CurrentActor, model_id: uuid.UUID, price_id: uuid.UUID) -> None:
        with problems():
            await prices.delete(actor, model_id, price_id)

    return router
