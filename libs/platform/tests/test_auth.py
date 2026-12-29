"""Token doğrulama: kullanıcı ve servis token'ları HTTP uçlarında denenir.

Yalnızca Keycloak taklit edilir (httpx2.MockTransport). Token'lar gerçek RSA anahtarlarıyla
imzalanır ve codit realm'inin verdiği token'larla aynı alanları taşır.
"""

import asyncio
import json
import logging
import time
from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Any

import httpx2
import jwt
import pytest
from codit_platform.auth import (
    Identity,
    TokenVerifier,
    User,
    add_auth,
    calling_service,
    current_admin,
    current_identity,
    current_user,
)
from codit_platform.http_client import ServiceClient, ServiceUnavailableError
from codit_platform.problems import add_problem_handlers
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

ISSUER = "http://127.0.0.1:8080/realms/codit"
UID = "7f1d8f0e-6f0a-4a39-9d0b-0a9b1c2d3e4f"
WID = "1c9e6679-7425-40de-944b-e07fc1f90ae7"
KEYS = {
    name: rsa.generate_private_key(public_exponent=65537, key_size=2048)
    for name in ("k1", "k2", "stranger")
}


class Keycloak:
    """Sahte Keycloak: açık anahtarlarını yayınlar, kaç kez sorulduğunu sayar."""

    def __init__(self) -> None:
        self.published = ["k1"]
        self.use = "sig"
        self.status = 200
        self.calls = 0

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/realms/codit/protocol/openid-connect/certs"
        self.calls += 1
        keys = [
            json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEYS[kid].public_key()))
            | {"kid": kid, "use": self.use, "alg": "RS256"}
            for kid in self.published
        ]
        return httpx2.Response(self.status, json={"keys": keys})


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _token(claims: dict[str, Any], key: str = "k1", kid: str | None = None) -> str:
    now = int(time.time())
    base = {"iss": ISSUER, "aud": "codit-api", "typ": "Bearer", "iat": now, "exp": now + 300}
    body = {name: value for name, value in (base | claims).items() if value is not None}
    return jwt.encode(body, KEYS[key], algorithm="RS256", headers={"kid": kid or key})


def _user_claims(**changes: Any) -> dict[str, Any]:
    claims = {
        "sub": "kc-1",
        "azp": "codit-web",
        "name": "Ayşe Yılmaz",
        "uid": UID,
        "wids": [WID],
        "roles": ["default-roles-codit", "user"],
    }
    return claims | changes


def _service_claims(**changes: Any) -> dict[str, Any]:
    return {"sub": "kc-9", "azp": "chat", "client_id": "chat"} | changes


@pytest.fixture
def keycloak() -> Keycloak:
    return Keycloak()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def client(keycloak: Keycloak, clock: Clock) -> Iterator[TestClient]:
    http = ServiceClient(
        "keycloak",
        "http://keycloak:8080",
        retry_base_delay=0,
        failure_threshold=1000,
        transport=httpx2.MockTransport(keycloak),
    )
    app = FastAPI()
    add_problem_handlers(app)
    add_auth(app, TokenVerifier(http, issuer=ISSUER, clock=clock))

    @app.get("/me")
    def me(user: Annotated[User, Depends(current_user)]) -> dict[str, Any]:
        return {
            "user_id": str(user.user_id),
            "workspace_ids": [str(item) for item in user.workspace_ids],
            "admin": "admin" in user.roles,
            "consents": sorted(user.consents),
        }

    @app.get("/admin")
    def admin(user: Annotated[User, Depends(current_admin)]) -> str:
        return str(user.user_id)

    @app.post("/first-login")
    def first_login(identity: Annotated[Identity, Depends(current_identity)]) -> dict[str, Any]:
        return {"subject": identity.subject, "name": identity.name}

    @app.post("/signed-in-at")
    def signed_in_at(identity: Annotated[Identity, Depends(current_identity)]) -> datetime | None:
        return identity.authenticated_at

    @app.post("/internal/reservations")
    def reserve(caller: Annotated[str, Depends(calling_service("chat", "media-jobs"))]) -> str:
        return caller

    with TestClient(app) as test_client:
        yield test_client


def _call(client: TestClient, path: str, token: str | None) -> httpx2.Response:
    headers = {} if token is None else {"Authorization": f"Bearer {token}"}
    return client.request("GET" if path == "/me" else "POST", path, headers=headers)


def _assert_rejected(response: httpx2.Response, code: str = "unauthenticated") -> None:
    assert (response.status_code, response.json()["code"]) == (401, code)
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["www-authenticate"] == "Bearer"


def test_gecerli_tokendan_kullanici_okunur(client: TestClient) -> None:
    response = _call(client, "/me", _token(_user_claims()))

    assert response.json() == {
        "user_id": UID,
        "workspace_ids": [WID],
        "admin": False,
        "consents": [],
    }


def test_onaylar_tokendan_okunur(client: TestClient) -> None:
    token = _token(_user_claims(consents=["terms:v1", "privacy_notice:v1"]))

    assert _call(client, "/me", token).json()["consents"] == ["privacy_notice:v1", "terms:v1"]


def test_parolanin_girildigi_zaman_okunur(client: TestClient) -> None:
    token = _token(_user_claims(auth_time=1765700000))

    assert _call(client, "/signed-in-at", token).json() == "2025-12-14T08:13:20Z"
    assert _call(client, "/signed-in-at", _token(_user_claims())).json() is None


def test_admin_rolu_okunur(client: TestClient) -> None:
    response = _call(client, "/me", _token(_user_claims(roles=["user", "admin"])))

    assert response.json()["admin"] is True


@pytest.mark.parametrize("path", ["/me", "/first-login", "/internal/reservations"])
def test_token_yoksa_401(client: TestClient, path: str) -> None:
    _assert_rejected(_call(client, path, None))


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(lambda: _token(_user_claims(exp=int(time.time()) - 60)), id="suresi-dolmus"),
        pytest.param(lambda: _token(_user_claims(exp=None)), id="suresiz"),
        pytest.param(lambda: _token(_user_claims(), key="stranger", kid="k1"), id="yanlis-imza"),
        pytest.param(lambda: _token(_user_claims(aud="account")), id="yanlis-hedef"),
        pytest.param(lambda: _token(_user_claims(aud=None)), id="hedefsiz"),
        pytest.param(lambda: _token(_user_claims(iss="http://kotu.test")), id="yanlis-yayinlayan"),
        pytest.param(lambda: _token(_user_claims(typ="ID")), id="kimlik-tokeni"),
        pytest.param(lambda: _token(_user_claims(uid="uuid-degil")), id="bozuk-uid"),
        pytest.param(lambda: _token(_user_claims(wids="uuid-degil")), id="bozuk-wids"),
        pytest.param(
            lambda: jwt.encode(_user_claims(), "", algorithm="none", headers={"kid": "k1"}),
            id="imzasiz",
        ),
        pytest.param(
            lambda: jwt.encode(_user_claims(), "s" * 32, algorithm="HS256", headers={"kid": "k1"}),
            id="baska-algoritma",
        ),
        pytest.param(lambda: "cop", id="token-degil"),
    ],
)
def test_gecersiz_token_401_alir(client: TestClient, token: Any) -> None:
    _assert_rejected(_call(client, "/me", token()))


def test_uid_olmayan_token_yalnizca_ilk_giriste_gecer(client: TestClient) -> None:
    token = _token(_user_claims(uid=None, wids=None))

    _assert_rejected(_call(client, "/me", token), code="profile_required")
    response = _call(client, "/first-login", token)
    assert response.json() == {"subject": "kc-1", "name": "Ayşe Yılmaz"}


@pytest.mark.parametrize("path", ["/me", "/first-login"])
def test_servis_tokeni_kullanici_yerine_gecemez(client: TestClient, path: str) -> None:
    _assert_rejected(_call(client, path, _token(_service_claims())))


def test_izinli_servis_internal_uca_girer(client: TestClient) -> None:
    response = _call(client, "/internal/reservations", _token(_service_claims()))

    assert response.json() == "chat"


def test_izinsiz_servis_403_alir(client: TestClient) -> None:
    response = _call(client, "/internal/reservations", _token(_service_claims(azp="usage")))

    assert (response.status_code, response.json()["code"]) == (403, "forbidden")


def test_kullanici_tokeni_internal_uca_giremez(client: TestClient) -> None:
    # azp izinli bir servisin adı olsa bile kullanıcı token'ı servis sayılmaz.
    token = _token(_user_claims(azp="chat"))

    assert _call(client, "/internal/reservations", token).status_code == 403


def test_anahtarlar_her_istekte_yeniden_sorulmaz(client: TestClient, keycloak: Keycloak) -> None:
    for _ in range(3):
        assert _call(client, "/me", _token(_user_claims())).status_code == 200

    assert keycloak.calls == 1


def test_keycloak_anahtar_degistirince_yeni_anahtar_alinir(
    client: TestClient, keycloak: Keycloak, clock: Clock
) -> None:
    _call(client, "/me", _token(_user_claims()))
    keycloak.published = ["k2", "k1"]
    clock.now += 30

    assert _call(client, "/me", _token(_user_claims(), key="k2")).status_code == 200


def test_uydurma_anahtar_kimlikleri_keycloaki_yormaz(
    client: TestClient, keycloak: Keycloak
) -> None:
    for number in range(5):
        _assert_rejected(_call(client, "/me", _token(_user_claims(), kid=f"uydurma-{number}")))

    assert keycloak.calls == 1


def test_kaldirilan_anahtar_bir_saat_sonra_gecmez(
    client: TestClient, keycloak: Keycloak, clock: Clock
) -> None:
    _call(client, "/me", _token(_user_claims()))
    keycloak.published = ["k2"]
    clock.now += 3600

    _assert_rejected(_call(client, "/me", _token(_user_claims())))


def test_keycloak_cokse_de_bilinen_anahtarla_devam_edilir(
    client: TestClient, keycloak: Keycloak, clock: Clock
) -> None:
    _call(client, "/me", _token(_user_claims()))
    keycloak.status = 503
    clock.now += 3600

    assert _call(client, "/me", _token(_user_claims())).status_code == 200


def test_anahtar_hic_alinamadiysa_503(client: TestClient, keycloak: Keycloak) -> None:
    keycloak.status = 503
    response = _call(client, "/me", _token(_user_claims()))
    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")

    keycloak.status = 200
    assert _call(client, "/me", _token(_user_claims())).status_code == 200


def test_bekleyen_istekler_coken_keycloaki_sirayla_denemez() -> None:
    calls = 0

    async def broken(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.01)
        return httpx2.Response(503)

    async def verify_together() -> list[Any]:
        transport = httpx2.MockTransport(broken)
        async with ServiceClient(
            "keycloak", "http://keycloak:8080", retry_base_delay=0, transport=transport
        ) as http:
            verifier = TokenVerifier(http, issuer=ISSUER)
            token = _token(_user_claims())
            results: list[Any] = await asyncio.gather(
                *(verifier.verify(token) for _ in range(10)), return_exceptions=True
            )
            return results

    results = asyncio.run(verify_together())

    assert {type(result) for result in results} == {ServiceUnavailableError}
    # Tek bir çağrı: ilk deneme ve iki tekrar. Diğer dokuz istek onun sonucunu paylaşır.
    assert calls == 3


def test_imza_icin_olmayan_anahtar_kullanilmaz(client: TestClient, keycloak: Keycloak) -> None:
    keycloak.use = "enc"

    _assert_rejected(_call(client, "/me", _token(_user_claims())))


def test_reddedilen_tokenin_nedeni_loga_yazilir_kendisi_yazilmaz(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    token = _token(_user_claims(exp=int(time.time()) - 60))
    with caplog.at_level(logging.INFO, logger="codit_platform.auth"):
        _call(client, "/me", token)

    (record,) = [r for r in caplog.records if r.name == "codit_platform.auth"]
    assert record.getMessage() == "auth.token_rejected"
    assert vars(record)["reason"] == "ExpiredSignatureError"
    assert token not in str(vars(record))


@pytest.mark.parametrize(
    ("claims", "expected"),
    [
        (_user_claims(roles=["user", "admin"], acr="mfa"), (200, None)),
        (_user_claims(roles=["user", "moderator"], acr="mfa"), (403, "forbidden")),
        # Rolü olmayan kişiye telefon kodu sorulmaz, kodu girse de panele giremez.
        (_user_claims(roles=["user"]), (403, "forbidden")),
        (_user_claims(roles=["user", "admin"], acr="password"), (401, "second_factor_required")),
        (_user_claims(roles=["user", "admin"], acr="1"), (401, "second_factor_required")),
        (_user_claims(roles=["user", "admin"]), (401, "second_factor_required")),
        # Kullanıcı ucu servis token'ını hiç kabul etmez.
        (_service_claims(), (401, "unauthenticated")),
    ],
)
def test_admin_ucuna_yalnizca_admin_girer(
    client: TestClient, claims: dict[str, Any], expected: tuple[int, str | None]
) -> None:
    response = client.get("/admin", headers={"Authorization": f"Bearer {_token(claims)}"})

    code = None if response.status_code == 200 else response.json()["code"]
    assert (response.status_code, code) == expected
