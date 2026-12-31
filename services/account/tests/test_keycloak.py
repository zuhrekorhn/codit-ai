"""Kimliklerin Keycloak'a yazılması. Keycloak httpx2.MockTransport ile taklit edilir."""

import json
import uuid
from typing import Any

import httpx2
import pytest
from codit_platform.http_client import (
    ServiceClient,
    ServiceTokenProvider,
    ServiceUnavailableError,
)

from account_service.adapters.keycloak import KeycloakIdentityProvider
from account_service.domain.consent import ConsentDocument
from account_service.domain.profile import AssignedIds, TokenClaims
from account_service.ports.identities import IdentityProviderUnavailableError

pytestmark = pytest.mark.anyio
IDS = AssignedIds(uuid.uuid4(), frozenset({uuid.uuid4(), uuid.uuid4()}))
CLAIMS = TokenClaims(IDS, frozenset({"terms:v1", "privacy_notice:v1"}))


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class Keycloak:
    """Tek kullanıcısı olan sahte Keycloak (26.8'in gerçek davranışına göre)."""

    def __init__(self) -> None:
        self.user: dict[str, Any] = {
            "id": "kc-1",
            "username": "ayse@codit.test",
            "email": "ayse@codit.test",
            "firstName": "Ayşe",
            "lastName": "Yılmaz",
            "enabled": True,
            "attributes": {"locale": ["tr"]},
        }
        self.token_status = 200
        self.put_status = 204
        self.delete_status = 204
        self.deleted = False
        self.updates: list[dict[str, Any]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/token"):
            return httpx2.Response(
                self.token_status, json={"access_token": "t-1", "expires_in": 300}
            )
        assert request.headers["authorization"] == "Bearer t-1"
        if request.url.path.endswith("/logout"):
            return httpx2.Response(204)
        assert request.url.path == "/admin/realms/codit/users/kc-1"
        if request.method == "GET":
            return httpx2.Response(200, json=self.user)
        if request.method == "DELETE":
            self.deleted = True
            return httpx2.Response(self.delete_status)
        self.updates.append(json.loads(request.content))
        return httpx2.Response(self.put_status)


def _provider(keycloak: Keycloak) -> KeycloakIdentityProvider:
    transport = httpx2.MockTransport(keycloak)
    plain = ServiceClient("keycloak", "http://keycloak", transport=transport, retry_base_delay=0)
    token = ServiceTokenProvider(plain, client_id="account-service", client_secret="gizli")
    return KeycloakIdentityProvider(
        ServiceClient(
            "keycloak", "http://keycloak", transport=transport, retry_base_delay=0, auth=token
        )
    )


async def test_kimlikler_yazilir_diger_bilgiler_korunur() -> None:
    keycloak = Keycloak()

    await _provider(keycloak).save_claims("kc-1", CLAIMS)

    assert keycloak.updates == [
        {
            "username": "ayse@codit.test",
            "email": "ayse@codit.test",
            "firstName": "Ayşe",
            "lastName": "Yılmaz",
            "attributes": {
                "locale": ["tr"],
                "uid": [str(IDS.user_id)],
                "wids": sorted(str(item) for item in IDS.workspace_ids),
                "consents": ["privacy_notice:v1", "terms:v1"],
            },
        }
    ]


async def test_giris_acilirken_diger_bilgiler_korunur() -> None:
    keycloak = Keycloak()

    await _provider(keycloak).reopen("kc-1")

    assert keycloak.updates == [
        {
            "username": "ayse@codit.test",
            "email": "ayse@codit.test",
            "firstName": "Ayşe",
            "lastName": "Yılmaz",
            "attributes": {"locale": ["tr"]},
            "enabled": True,
        }
    ]


async def test_hesabin_acik_kapali_durumuna_dokunulmaz() -> None:
    keycloak = Keycloak()

    await _provider(keycloak).save_claims("kc-1", CLAIMS)

    assert "enabled" not in keycloak.updates[0]


@pytest.mark.parametrize(
    ("field", "status"), [("put_status", 403), ("put_status", 503), ("token_status", 401)]
)
async def test_yazilamazsa_servis_yok_hatasi_verir(field: str, status: int) -> None:
    keycloak = Keycloak()
    setattr(keycloak, field, status)

    with pytest.raises(ServiceUnavailableError):
        await _provider(keycloak).save_claims("kc-1", CLAIMS)


async def test_kayit_formunda_isaretlenen_metinler_okunur() -> None:
    keycloak = Keycloak()
    keycloak.user["attributes"] |= {
        "signup_terms": ["", "v1"],
        "signup_privacy_notice": ["v1"],
        "signup_product_improvement": [""],
        "consents": ["marketing:v1"],
    }

    approved = await _provider(keycloak).approved_documents("kc-1")

    assert approved == (ConsentDocument("terms", "v1"), ConsentDocument("privacy_notice", "v1"))


async def test_formdan_gelmeyen_kullanicinin_isaretledigi_metin_yoktur() -> None:
    keycloak = Keycloak()
    del keycloak.user["attributes"]

    assert await _provider(keycloak).approved_documents("kc-1") == ()


@pytest.mark.parametrize("status", [204, 404])
async def test_kayit_silinir_zaten_yoksa_hata_vermez(status: int) -> None:
    keycloak = Keycloak()
    keycloak.delete_status = status

    await _provider(keycloak).erase("kc-1")

    assert keycloak.deleted


async def test_silinen_kisinin_epostasi_yonetici_kaydina_gecmez() -> None:
    """Keycloak silme kaydına kullanıcı adını yazar, o da e-postadır. Kayıt 20 gün daha durur."""
    keycloak = Keycloak()

    await _provider(keycloak).erase("kc-1")

    assert keycloak.deleted
    assert keycloak.updates == [
        {
            "username": "kc-1@silindi.invalid",
            "email": "kc-1@silindi.invalid",
            "attributes": {"locale": ["tr"]},
        }
    ]


async def test_epostasi_degistirilemeyen_kayit_silinmez() -> None:
    keycloak = Keycloak()
    keycloak.put_status = 500

    with pytest.raises(IdentityProviderUnavailableError):
        await _provider(keycloak).erase("kc-1")

    assert not keycloak.deleted


async def test_kayit_silinemezse_sonra_denenecegi_anlasilir() -> None:
    keycloak = Keycloak()
    keycloak.delete_status = 403

    with pytest.raises(IdentityProviderUnavailableError):
        await _provider(keycloak).erase("kc-1")
