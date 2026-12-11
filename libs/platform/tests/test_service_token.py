"""Servis token'ı: Keycloak'tan client credentials ile alınır, süresi dolana kadar saklanır.

Keycloak ve çağrılan servis httpx2.MockTransport ile taklit edilir. Saat dışarıdan verilir.
"""

import asyncio
from urllib.parse import parse_qs

import httpx2
import pytest
from codit_platform.http_client import (
    ServiceClient,
    ServiceTokenError,
    ServiceTokenProvider,
    ServiceUnavailableError,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Keycloak:
    """Sahte Keycloak. Her istekte yeni bir token verir: t-1, t-2..."""

    def __init__(self, status: int = 200, expires_in: int = 300) -> None:
        self.status = status
        self.expires_in = expires_in
        self.requests: list[httpx2.Request] = []

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        await asyncio.sleep(0)
        if self.status != 200:
            return httpx2.Response(self.status, json={"error": "unauthorized_client"})
        token = f"t-{len(self.requests)}"
        return httpx2.Response(
            200,
            json={"access_token": token, "expires_in": self.expires_in, "token_type": "Bearer"},
        )


class Billing:
    """Sahte billing. Geçerli token'ları alır, gelen Authorization başlıklarını saklar."""

    def __init__(self, valid: set[str] | None = None) -> None:
        self.valid = valid
        self.status = 200
        self.authorizations: list[str | None] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        auth = request.headers.get("authorization")
        self.authorizations.append(auth)
        if self.valid is not None and auth not in {f"Bearer {t}" for t in self.valid}:
            return httpx2.Response(401)
        return httpx2.Response(self.status)


def _provider(keycloak: Keycloak, clock: Clock) -> ServiceTokenProvider:
    client = ServiceClient(
        "keycloak",
        "http://keycloak:8080",
        transport=httpx2.MockTransport(keycloak),
        retry_base_delay=0,
        clock=clock,
    )
    return ServiceTokenProvider(client, client_id="chat", client_secret="gizli", clock=clock)


def _billing(billing: Billing, provider: ServiceTokenProvider, clock: Clock) -> ServiceClient:
    return ServiceClient(
        "billing",
        "http://billing:8000",
        transport=httpx2.MockTransport(billing),
        retry_base_delay=0,
        clock=clock,
        auth=provider,
    )


async def test_token_client_credentials_ile_alinir_ve_istege_eklenir() -> None:
    clock = Clock()
    keycloak, billing = Keycloak(), Billing()
    async with _billing(billing, _provider(keycloak, clock), clock) as client:
        await client.get("/internal/reservations/r-1")

    (request,) = keycloak.requests
    assert request.method == "POST"
    assert request.url.path == "/realms/codit/protocol/openid-connect/token"
    assert parse_qs(request.content.decode()) == {
        "grant_type": ["client_credentials"],
        "client_id": ["chat"],
        "client_secret": ["gizli"],
    }
    assert billing.authorizations == ["Bearer t-1"]


async def test_token_suresi_dolmadan_otuz_saniye_oncesine_kadar_saklanir() -> None:
    clock = Clock()
    keycloak, billing = Keycloak(expires_in=300), Billing()
    async with _billing(billing, _provider(keycloak, clock), clock) as client:
        await client.get("/internal/reservations/r-1")
        clock.now += 269
        await client.get("/internal/reservations/r-1")
        clock.now += 1
        await client.get("/internal/reservations/r-1")

    assert billing.authorizations == ["Bearer t-1", "Bearer t-1", "Bearer t-2"]


async def test_ayni_anda_gelen_istekler_icin_keycloaka_tek_istek_gider() -> None:
    clock = Clock()
    keycloak, billing = Keycloak(), Billing()
    async with _billing(billing, _provider(keycloak, clock), clock) as client:
        await asyncio.gather(*(client.get("/internal/reservations/r-1") for _ in range(10)))

    assert len(keycloak.requests) == 1
    assert billing.authorizations == ["Bearer t-1"] * 10


async def test_reddedilen_token_yenilenir_ve_istek_bir_kez_tekrarlanir() -> None:
    # Örnek: Keycloak yeniden kuruldu, saklanan token artık geçmiyor.
    clock = Clock()
    keycloak, billing = Keycloak(), Billing(valid={"t-2"})
    async with _billing(billing, _provider(keycloak, clock), clock) as client:
        response = await client.get("/internal/reservations/r-1")

    assert response.status_code == 200
    assert billing.authorizations == ["Bearer t-1", "Bearer t-2"]


async def test_yeni_token_da_reddedilirse_401_cagirana_doner() -> None:
    clock = Clock()
    keycloak, billing = Keycloak(), Billing(valid=set())
    async with _billing(billing, _provider(keycloak, clock), clock) as client:
        response = await client.get("/internal/reservations/r-1")

    assert response.status_code == 401
    assert len(billing.authorizations) == 2


async def test_akan_cevap_da_token_tasir_ve_reddedilince_yenilenir() -> None:
    # 401'de karşı servis işi hiç başlatmamıştır, bu yüzden akış da yeniden açılabilir.
    clock = Clock()
    keycloak, model = Keycloak(), Billing(valid={"t-2"})
    async with (
        _billing(model, _provider(keycloak, clock), clock) as client,
        client.stream("POST", "/internal/completions", json={}) as response,
    ):
        assert response.status_code == 200

    assert model.authorizations == ["Bearer t-1", "Bearer t-2"]


async def test_keycloak_cokerse_hedef_servisin_devresi_acilmaz() -> None:
    clock = Clock()
    keycloak, billing = Keycloak(status=503), Billing()
    async with _billing(billing, _provider(keycloak, clock), clock) as client:
        for _ in range(5):
            with pytest.raises(ServiceUnavailableError) as error:
                await client.get("/internal/reservations/r-1")
            assert error.value.service == "keycloak"

        keycloak.status = 200
        clock.now += 30  # Keycloak'ın devresi açıldı, kapanması için süre geçmeli.
        response = await client.get("/internal/reservations/r-1")

    assert response.status_code == 200
    assert billing.authorizations == ["Bearer t-16"]


async def test_keycloak_sirri_reddederse_token_hatasi_verir() -> None:
    clock = Clock()
    keycloak, billing = Keycloak(status=401), Billing()
    async with _billing(billing, _provider(keycloak, clock), clock) as client:
        with pytest.raises(ServiceTokenError):
            await client.get("/internal/reservations/r-1")

    assert billing.authorizations == []
