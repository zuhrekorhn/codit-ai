"""billing'in rezerv uçlarını çağıran istemci. billing sahtedir."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest
from codit_platform.http_client import ServiceClient, ServiceUnavailableError

from chat_service.adapters import billing_credits
from chat_service.adapters.billing_credits import BillingCredits
from chat_service.domain.owner import Guest, Member
from chat_service.ports.credits import (
    InsufficientCreditError,
    SpendingLimitedError,
    WorkspaceClosedError,
)

pytestmark = pytest.mark.anyio
MEMBER, GUEST = Member(uuid.uuid4(), uuid.uuid4()), Guest(uuid.uuid4())
ANSWER, RESERVATION = uuid.uuid4(), uuid.uuid4()


class Billing:
    def __init__(self) -> None:
        self.reserve: tuple[int, dict[str, Any]] = (200, {"reservation_id": str(RESERVATION)})
        # İptal isteklerine sırayla verilecek durumlar. Bitince 204 döner.
        self.cancel_statuses: list[int] = []
        self.cancels: list[dict[str, Any]] = []
        self.bodies: list[dict[str, Any]] = []
        self.gate: asyncio.Event | None = None
        # Bugünün sınırları: durum kodu, genel sınır dolu mu, ücretsiz sınır dolu mu.
        self.today = (200, False, False)

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/internal/spending-limits/today":
            status, total, free = self.today
            return httpx2.Response(status, json={"is_total_full": total, "is_free_full": free})
        body = json.loads(request.content)
        if request.url.path == "/internal/reservations/cancel":
            if self.gate is not None:
                await self.gate.wait()
            self.cancels.append(body)
            status = self.cancel_statuses.pop(0) if self.cancel_statuses else 204
            return httpx2.Response(status, json={} if status != 204 else None)
        self.bodies.append(body)
        status, answer = self.reserve
        return httpx2.Response(status, json=answer, headers={"Retry-After": "90"})


@pytest.fixture
def billing() -> Billing:
    return Billing()


@pytest.fixture
async def credits_(billing: Billing) -> AsyncIterator[BillingCredits]:
    def client() -> ServiceClient:
        transport = httpx2.MockTransport(billing)
        return ServiceClient("billing", "http://billing", transport=transport, retry_base_delay=0)

    async with client() as reserving, client() as cancelling:
        yield BillingCredits(reserving, cancelling=cancelling, max_answer_seconds=300)


@pytest.mark.parametrize(
    ("today", "member", "guest"),
    [
        ((200, False, False), False, False),
        ((200, True, False), True, True),
        # Üyenin ücretli kredisi olabilir, ona rezerv karar verir.
        ((200, False, True), False, True),
        ((503, True, True), False, False),
        ((403, True, True), False, False),
    ],
    ids=["yer var", "genel dolu", "ücretsiz dolu", "cevap yok", "yetki yok"],
)
async def test_gunun_sinirinin_dolup_dolmadigi_ogrenilir(
    credits_: BillingCredits,
    billing: Billing,
    today: tuple[int, bool, bool],
    member: bool,
    guest: bool,
) -> None:
    billing.today = today

    assert await credits_.is_day_full(MEMBER) is member
    assert await credits_.is_day_full(GUEST) is guest


async def test_misafir_yalnizca_frende_yer_ister(
    credits_: BillingCredits, billing: Billing
) -> None:
    billing.reserve = (200, {"reservation_id": None})

    assert await credits_.reserve(GUEST, ANSWER, 900) is None

    (body,) = billing.bodies
    assert (body["workspace_id"], body["trial_session_id"]) == (None, str(GUEST.trial_session_id))


async def test_uyenin_rezervinin_kimligi_doner(credits_: BillingCredits) -> None:
    assert await credits_.reserve(MEMBER, ANSWER, 900) == RESERVATION


async def test_ret_karsilanan_tutari_tasir(credits_: BillingCredits, billing: Billing) -> None:
    billing.reserve = (402, {"code": "insufficient_credit", "available_cost": 420})
    with pytest.raises(InsufficientCreditError) as credit:
        await credits_.reserve(MEMBER, ANSWER, 900)
    assert credit.value.available_cost == 420

    billing.reserve = (429, {"code": "free_daily_limit_reached", "available_cost": 70})
    with pytest.raises(SpendingLimitedError) as limit:
        await credits_.reserve(MEMBER, ANSWER, 900)
    error = limit.value
    assert (error.code, error.available_cost) == ("free_daily_limit_reached", 70)
    assert error.retry_after == "90"


async def test_silinmis_hesap_ayri_hatadir(credits_: BillingCredits, billing: Billing) -> None:
    billing.reserve = (409, {"code": "workspace_closed"})

    with pytest.raises(WorkspaceClosedError):
        await credits_.reserve(MEMBER, ANSWER, 900)


async def test_iptal_cagirani_bekletmez_ve_gecici_hatada_tekrarlanir(
    credits_: BillingCredits, billing: Billing
) -> None:
    billing.gate = asyncio.Event()
    billing.cancel_statuses = [503]

    credits_.cancel(ANSWER)
    await asyncio.sleep(0)
    assert billing.cancels == []

    billing.gate.set()
    await credits_.aclose()
    assert billing.cancels == [{"source": "chat", "ref_id": str(ANSWER)}] * 2


async def test_iptali_isteyen_gorev_kesilse_de_iptal_gider(
    credits_: BillingCredits, billing: Billing
) -> None:
    async def request() -> None:
        try:
            await asyncio.sleep(60)
        except BaseException:
            credits_.cancel(ANSWER)
            raise

    task = asyncio.create_task(request())
    await asyncio.sleep(0)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)

    await credits_.aclose()
    assert len(billing.cancels) == 1


async def test_rezerv_devresi_acikken_de_iptal_gider(
    credits_: BillingCredits, billing: Billing
) -> None:
    billing.reserve = (503, {"code": "service_unavailable"})
    for _ in range(6):
        with pytest.raises(ServiceUnavailableError):
            await credits_.reserve(MEMBER, ANSWER, 900)

    credits_.cancel(ANSWER)
    await credits_.aclose()

    assert len(billing.cancels) == 1


async def test_iletilemeyen_iptal_hata_vermez_ve_loga_yazilir(
    credits_: BillingCredits, billing: Billing, caplog: pytest.LogCaptureFixture
) -> None:
    billing.cancel_statuses = [403]

    credits_.cancel(ANSWER)
    await credits_.aclose()

    assert "billing.cancel_not_delivered" in caplog.messages


async def test_kapanis_takilan_iptali_uzun_beklemez(
    credits_: BillingCredits, billing: Billing, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(billing_credits, "CLOSE_SECONDS", 0.05)
    billing.gate = asyncio.Event()
    credits_.cancel(ANSWER)

    async with asyncio.timeout(2):
        await credits_.aclose()

    billing.gate.set()
    await credits_.aclose()
