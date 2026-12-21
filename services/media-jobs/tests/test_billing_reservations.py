"""billing'in rezerv uçlarını çağıran istemci. billing sahtedir."""

import json
import logging
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest
from codit_platform.http_client import ServiceClient, ServiceTokenError

from media_jobs_service.adapters.billing_reservations import BillingReservations
from media_jobs_service.ports.reservations import (
    CreditRefusedError,
    ReservationCancelledError,
    WorkspaceClosedError,
)
from media_jobs_service.ports.unavailable import UnavailableError

pytestmark = pytest.mark.anyio
JOB, WORKSPACE, RESERVATION = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


class Billing:
    def __init__(self) -> None:
        self.reserve: tuple[int, Any] = (200, {"reservation_id": str(RESERVATION)})
        self.cancel_status = 204
        self.requests: list[tuple[str, str, dict[str, Any]]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        self.requests.append((request.url.host, request.url.path, body))
        if request.url.path == "/internal/reservations/cancel":
            return httpx2.Response(self.cancel_status)
        status, answer = self.reserve
        return httpx2.Response(status, json=answer, headers={"Retry-After": "90"})


class RefusedToken:
    async def token(self) -> str:
        raise ServiceTokenError

    def invalidate(self, token: str) -> bool:
        return False


@pytest.fixture
def billing() -> Billing:
    return Billing()


def _client(billing: Billing, host: str, **options: Any) -> ServiceClient:
    transport = httpx2.MockTransport(billing)
    return ServiceClient(
        "billing", f"http://{host}", transport=transport, retry_base_delay=0, **options
    )


@pytest.fixture
async def reservations(billing: Billing) -> AsyncIterator[BillingReservations]:
    async with _client(billing, "billing") as reserving, _client(billing, "iptal") as cancelling:
        yield BillingReservations(reserving, cancelling=cancelling)


async def _reserve(reservations: BillingReservations) -> uuid.UUID:
    return await reservations.reserve(JOB, WORKSPACE, 3_213_000, 300)


async def test_rezervin_kimligi_doner(reservations: BillingReservations, billing: Billing) -> None:
    assert await _reserve(reservations) == RESERVATION

    assert billing.requests == [
        (
            "billing",
            "/internal/reservations",
            {
                "source": "media",
                "ref_id": str(JOB),
                "workspace_id": str(WORKSPACE),
                "trial_session_id": None,
                "kind": "image",
                "estimated_cost": 3_213_000,
                "max_duration_seconds": 300,
            },
        )
    ]


@pytest.mark.parametrize(
    ("status", "body", "fields", "retry_after"),
    [
        (
            402,
            {"code": "insufficient_credit", "available_cost": 420, "required_cost": 3_213_000},
            {"available_cost": 420, "required_cost": 3_213_000},
            "90",
        ),
        (
            429,
            {"code": "daily_spending_limit_reached", "available_cost": None},
            {"available_cost": None},
            "90",
        ),
    ],
    ids=["kredi", "fren"],
)
async def test_ret_kodu_ve_alanlariyla_doner(
    reservations: BillingReservations,
    billing: Billing,
    status: int,
    body: dict[str, Any],
    fields: dict[str, Any],
    retry_after: str,
) -> None:
    billing.reserve = (status, body | {"title": "metin", "detail": "metin"})

    with pytest.raises(CreditRefusedError) as error:
        await _reserve(reservations)

    assert (error.value.status, error.value.code) == (status, body["code"])
    assert error.value.fields == fields
    assert error.value.retry_after == retry_after


async def test_kapatilmis_calisma_alani(
    reservations: BillingReservations, billing: Billing
) -> None:
    billing.reserve = (409, {"code": "workspace_closed"})

    with pytest.raises(WorkspaceClosedError):
        await _reserve(reservations)


async def test_iptal_edilmis_rezerv(reservations: BillingReservations, billing: Billing) -> None:
    billing.reserve = (409, {"code": "reservation_cancelled"})

    with pytest.raises(ReservationCancelledError):
        await _reserve(reservations)


@pytest.mark.parametrize(
    "answer",
    [
        (409, {"code": "reservation_conflict"}),
        (403, {"code": "forbidden"}),
        (422, {"code": "validation_failed"}),
        (429, {}),
        (500, {"code": "internal_error"}),
    ],
    ids=["çakışma", "yetki", "alanlar", "kodsuz fren", "kod hatası"],
)
async def test_diger_retler_hata_loguyla_cevapsiz_sayilir(
    reservations: BillingReservations,
    billing: Billing,
    answer: tuple[int, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    billing.reserve = answer

    with caplog.at_level(logging.ERROR), pytest.raises(UnavailableError):
        await _reserve(reservations)

    assert [r.getMessage() for r in caplog.records] == ["billing.reserve_refused"]


@pytest.mark.parametrize(
    "body", [{"reservation_id": None}, {}, {"reservation_id": "kimlik değil"}, []]
)
async def test_kimliksiz_rezerv_kabul_edilmez(
    reservations: BillingReservations, billing: Billing, body: Any, caplog: pytest.LogCaptureFixture
) -> None:
    billing.reserve = (200, body)

    with caplog.at_level(logging.ERROR), pytest.raises(UnavailableError):
        await _reserve(reservations)

    assert [r.getMessage() for r in caplog.records] == ["billing.reservation_without_id"]


async def test_rezerv_gecici_hatada_tekrar_denenir(
    reservations: BillingReservations, billing: Billing
) -> None:
    billing.reserve = (503, {"code": "service_unavailable"})

    with pytest.raises(UnavailableError):
        await _reserve(reservations)

    assert len(billing.requests) == 3


async def test_iptal_kendi_istemcisiyle_gider(
    reservations: BillingReservations, billing: Billing
) -> None:
    await reservations.cancel(JOB)

    assert billing.requests == [
        ("iptal", "/internal/reservations/cancel", {"source": "media", "ref_id": str(JOB)})
    ]


@pytest.mark.parametrize("status", [503, 403, 500])
async def test_ulasmayan_iptal_tekrar_denenmez(
    reservations: BillingReservations, billing: Billing, status: int
) -> None:
    billing.cancel_status = status

    with pytest.raises(UnavailableError):
        await reservations.cancel(JOB)

    assert len(billing.requests) == 1


async def test_token_alinamazsa_cevapsiz_sayilir(
    billing: Billing, caplog: pytest.LogCaptureFixture
) -> None:
    async with (
        _client(billing, "billing", auth=RefusedToken()) as reserving,
        _client(billing, "iptal", auth=RefusedToken()) as cancelling,
    ):
        reservations = BillingReservations(reserving, cancelling=cancelling)
        with caplog.at_level(logging.ERROR):
            with pytest.raises(UnavailableError):
                await _reserve(reservations)
            with pytest.raises(UnavailableError):
                await reservations.cancel(JOB)

    assert billing.requests == []
    assert [r.getMessage() for r in caplog.records] == ["billing.token_refused"] * 2
