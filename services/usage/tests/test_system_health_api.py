"""GET /v1/admin/usage/system-health: gerçek uygulama, hiçbir parçaya ulaşamadan."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

import pytest
from httpx2 import AsyncClient

pytestmark = pytest.mark.anyio

URL = "/v1/admin/usage/system-health"

type SignIn = Callable[..., AbstractAsyncContextManager[AsyncClient]]


async def test_hicbir_parca_cevap_vermese_de_uc_200_doner(admin_client: AsyncClient) -> None:
    response = await admin_client.get(URL)

    assert response.status_code == 200, response.text
    body = response.json()
    assert {service["status"] for service in body["services"]} == {"unreachable"}
    assert {worker["status"] for worker in body["workers"]} == {"unknown"}
    assert {part["name"]: part["status"] for part in body["dependencies"]} == {
        "postgresql": "unknown",
        "redis": "unknown",
        "rabbitmq": "unreachable",
        "litellm": "unreachable",
        "keycloak": "unreachable",
    }
    assert body["queues"][0] == {
        "service": "chat",
        "status": "unknown",
        "waiting": None,
        "dead_lettered": None,
    }
    assert "127.0.0.1" not in response.text


async def test_yonetici_olmayan_goremez(sign_in: SignIn) -> None:
    async with sign_in("user") as client:
        assert (await client.get(URL)).status_code == 403
