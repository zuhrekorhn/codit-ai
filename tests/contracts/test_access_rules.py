"""Hiçbir uç yetkisiz birine açık mı? (#370)

Bütün servislerin bütün uçlarına sırayla girişsiz, sıradan üye, moderatör, başka bir çalışma
alanının üyesi ve yabancı bir servis olarak istek atar. Uçların listesi koddan okunur, bu yüzden
yeni yazılan uç kendiliğinden denenir.

Uygulamaların veritabanı yoktur. Kontrolü unutan uç 4xx yerine veritabanı hatası verir ya da
isteği kabul eder, test iki durumda da kırmızı olur.
"""

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from codit_platform.signing_keys import InvalidTokenError
from httpx2 import ASGITransport, AsyncClient, Response
from service_apps import APPS

pytestmark = pytest.mark.anyio

type Endpoint = tuple[str, str, str]

METHODS = {"get", "post", "put", "patch", "delete"}
OWN_WORKSPACE = str(uuid.uuid4())
OTHER_ID = str(uuid.uuid4())
# Girişsiz açılması gereken uçlar. Buraya eklenen her uç bilinçli bir karardır.
PUBLIC: set[Endpoint] = {
    # Site bunu giriş yapmamış ziyaretçi için okur. İçinde kişisel bilgi ve sınırlar yoktur.
    ("account", "get", "/v1/signup-options"),
    # Misafirin oturumunu açar. Onu giriş değil, Turnstile ve günlük sınırlar korur.
    ("account", "post", "/v1/trial-sessions"),
}
# Bazı uçlar önce adresteki zorunlu değerlere bakar. Eksik olursa istek yetki kontrolüne varmaz.
QUERY: dict[Endpoint, dict[str, str]] = {
    ("media-jobs", "get", "/v1/workspaces/{workspace_id}/media/estimate"): {
        "kind": "image",
        "aspect": "square",
        "quality": "low",
    },
}


def _endpoints() -> Iterator[Endpoint]:
    for service, create in APPS.items():
        for path, item in create().openapi()["paths"].items():
            yield from ((service, method, path) for method in item if method in METHODS)


ENDPOINTS = sorted(_endpoints())
ADMIN = [one for one in ENDPOINTS if one[2].startswith("/v1/admin/")]
INTERNAL = [one for one in ENDPOINTS if one[2].startswith("/internal/")]
IN_WORKSPACE = [one for one in ENDPOINTS if one[2].startswith("/v1/workspaces/{workspace_id}/")]


class _FakeVerifier:
    """Token'ın kendisi içindeki bilgilerdir. İmzayı libs/platform'un testleri dener."""

    async def verify(self, token: str) -> dict[str, Any]:
        try:
            claims: dict[str, Any] = json.loads(token)
        except ValueError:
            raise InvalidTokenError("malformed") from None
        return claims


def _user(*roles: str) -> dict[str, Any]:
    return {
        "sub": "kc-1",
        "uid": str(uuid.uuid4()),
        "wids": [OWN_WORKSPACE],
        "roles": list(roles),
        "acr": "mfa",
        # Onayı eksik diye değil, yetkisi olmadığı için reddedilsin.
        "consents": ["terms:v1", "privacy_notice:v1"],
    }


async def _call(endpoint: Endpoint, claims: dict[str, Any] | None) -> Response:
    service, method, path = endpoint
    app = APPS[service]()
    app.state.token_verifier = _FakeVerifier()
    query = QUERY.get(endpoint)
    headers = {} if claims is None else {"Authorization": f"Bearer {json.dumps(claims)}"}
    for part in path.split("/"):
        if part.startswith("{"):
            path = path.replace(part, OTHER_ID)
    transport = ASGITransport(app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://servis") as client:
        return await client.request(method, path, headers=headers, params=query)


def test_uclar_bulunuyor() -> None:
    # Liste boş kalırsa aşağıdaki testler hiçbir şey denemeden geçerdi.
    assert {service for service, _, _ in ENDPOINTS} == set(APPS)
    assert len(ADMIN) > 50
    assert len(INTERNAL) > 10
    assert len(IN_WORKSPACE) > 15


@pytest.mark.parametrize("endpoint", ENDPOINTS, ids=" ".join)
async def test_girissiz_istek_reddedilir(endpoint: Endpoint) -> None:
    response = await _call(endpoint, None)
    assert (response.status_code != 401) == (endpoint in PUBLIC), response.text


@pytest.mark.parametrize("endpoint", ADMIN, ids=" ".join)
async def test_yonetici_ucu_uyeye_moderatore_ve_servise_kapali(endpoint: Endpoint) -> None:
    for role in ("user", "moderator"):
        assert (await _call(endpoint, _user(role))).status_code == 403, role
    # Yönetici telefon kodunu girmeden aldığı token'la da giremez.
    without_code = await _call(endpoint, _user("admin") | {"acr": "password"})
    assert (without_code.status_code, without_code.json()["code"]) == (
        401,
        "second_factor_required",
    )
    assert (await _call(endpoint, {"sub": "s", "azp": "codit-chat"})).status_code == 401


@pytest.mark.parametrize("endpoint", IN_WORKSPACE, ids=" ".join)
async def test_baskasinin_calisma_alani_yokmus_gibi_gorunur(endpoint: Endpoint) -> None:
    # Yönetici de üyelerin sohbetine, dosyasına ve bakiyesine bu uçlardan ulaşamaz.
    for role in ("user", "admin"):
        assert (await _call(endpoint, _user(role))).status_code == 404, role


@pytest.mark.parametrize("endpoint", INTERNAL, ids=" ".join)
async def test_ic_uc_kullaniciya_ve_yabanci_servise_kapali(endpoint: Endpoint) -> None:
    assert (await _call(endpoint, _user("admin"))).status_code == 403
    assert (await _call(endpoint, {"sub": "s", "azp": "yabanci"})).status_code == 403
