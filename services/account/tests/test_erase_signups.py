"""E-postasını doğrulamayan üyelik denemelerinin silinmesi (EraseUnverifiedSignups)."""

import json
import uuid
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
from codit_platform.http_client import ServiceClient, ServiceTokenProvider

from account_service.adapters.keycloak import KeycloakIdentityProvider
from account_service.application.erase_signups import EraseUnverifiedSignups
from account_service.domain.profile import NewProfile, Profile, UserRegistered
from account_service.ports.identities import IdentityProviderUnavailableError

pytestmark = pytest.mark.anyio
OLD = timedelta(days=7, minutes=1)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _user(user_id: str, *, age: timedelta = OLD, **changes: Any) -> dict[str, Any]:
    """Kayıt formunu doldurup e-postasını doğrulamamış kişi."""
    created = datetime.now(UTC) - age
    return {
        "id": user_id,
        "email": f"{user_id}@codit.test",
        "emailVerified": False,
        "enabled": True,
        "createdTimestamp": int(created.timestamp() * 1000),
        "attributes": {"signup_terms": ["v1"]},
    } | changes


class Keycloak:
    """Yalnızca kullanıcı listesini, tek kullanıcıyı ve silmeyi bilen sahte Keycloak."""

    def __init__(self, *users: dict[str, Any]) -> None:
        self.users = {user["id"]: user for user in users}
        self.status = 200
        # Listeden sonra, silinmeden hemen önce e-postasını doğrulayan kişiler.
        self.verified_after_list: Collection[str] = ()
        # Silindiği anda taşıdığı e-posta. Keycloak'ın yönetici kaydına bu yazılır.
        self.deleted_as: list[str] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/token"):
            return httpx2.Response(200, json={"access_token": "t-1", "expires_in": 300})
        if self.status != 200:
            return httpx2.Response(self.status)
        user_id = request.url.path.removeprefix("/admin/realms/codit/users").strip("/")
        if not user_id:
            query = request.url.params
            assert query["emailVerified"] == "false"
            assert query["briefRepresentation"] == "false"
            first = int(query["first"])
            waiting = [user for user in self.users.values() if not user["emailVerified"]]
            return httpx2.Response(200, json=waiting[first : first + int(query["max"])])
        if user_id not in self.users:
            return httpx2.Response(404)
        if request.method == "PUT":
            self.users[user_id] |= json.loads(request.content)
            return httpx2.Response(204)
        if request.method == "DELETE":
            self.deleted_as.append(self.users.pop(user_id)["email"])
            return httpx2.Response(204)
        if user_id in self.verified_after_list:
            self.users[user_id]["emailVerified"] = True
        return httpx2.Response(200, content=json.dumps(self.users[user_id]))


class Profiles:
    """Profili açılmış kişiler. Silinen hesabın satırı da durur."""

    def __init__(self, *subjects: str) -> None:
        self._subjects = subjects

    async def by_subject(self, subject: str) -> Profile | None:
        if subject not in self._subjects:
            return None
        return Profile(uuid.uuid4(), "Ayşe Yılmaz", datetime.now(UTC), ())

    async def add(self, profile: NewProfile, event: UserRegistered) -> bool:
        raise NotImplementedError


def _erase(keycloak: Keycloak, *with_profile: str) -> EraseUnverifiedSignups:
    transport = httpx2.MockTransport(keycloak)
    plain = ServiceClient("keycloak", "http://keycloak", transport=transport, retry_base_delay=0)
    token = ServiceTokenProvider(plain, client_id="account-service", client_secret="gizli")
    admin = ServiceClient(
        "keycloak", "http://keycloak", transport=transport, retry_base_delay=0, auth=token
    )
    return EraseUnverifiedSignups(Profiles(*with_profile), KeycloakIdentityProvider(admin))


async def test_yedi_gun_icinde_dogrulanmayan_uyelik_silinir() -> None:
    keycloak = Keycloak(_user("eski"), _user("yeni", age=timedelta(days=6, hours=23)))

    assert await _erase(keycloak)() is True

    assert list(keycloak.users) == ["yeni"]
    assert keycloak.deleted_as == ["eski@silindi.invalid"]


async def test_kayit_formundan_gelmeyen_hesaba_dokunulmaz() -> None:
    """Keycloak servis hesaplarını da doğrulanmamış listeler. Elle açılan yönetici de öyledir."""
    keycloak = Keycloak(_user("servis", attributes={}), _user("yonetici", attributes=None))

    await _erase(keycloak)()

    assert set(keycloak.users) == {"servis", "yonetici"}


async def test_profili_olan_uyeye_dokunulmaz() -> None:
    """Doğrulama açılmadan önceki üyeler, engellenenler ve silinmeyi bekleyenler."""
    keycloak = Keycloak(_user("uye"), _user("engelli", enabled=False), _user("eski"))

    await _erase(keycloak, "uye", "engelli")()

    assert set(keycloak.users) == {"uye", "engelli"}


async def test_silinmeden_hemen_once_dogrulayan_kisi_kalir() -> None:
    keycloak = Keycloak(_user("son-anda"))
    keycloak.verified_after_list = {"son-anda"}

    assert await _erase(keycloak)() is True

    assert list(keycloak.users) == ["son-anda"]


async def test_silinmeyen_kayitlar_arkadakileri_gizlemez() -> None:
    """Liste sayfa sayfa okunur. İlk sayfa hiç silinmeyecek kişilerle dolu olabilir."""
    members = [f"uye-{number}" for number in range(150)]
    keycloak = Keycloak(*(_user(name) for name in members), _user("eski"))

    await _erase(keycloak, *members)()

    assert set(keycloak.users) == set(members)


async def test_bir_turda_en_fazla_yuz_kayit_silinir() -> None:
    keycloak = Keycloak(*(_user(f"eski-{number}") for number in range(130)))

    await _erase(keycloak)()
    assert len(keycloak.users) == 30

    await _erase(keycloak)()
    assert keycloak.users == {}


async def test_keycloak_cevap_vermezse_tur_basarili_sayilmaz() -> None:
    keycloak = Keycloak(_user("eski"))
    keycloak.status = 503

    with pytest.raises(IdentityProviderUnavailableError):
        await _erase(keycloak)()

    assert list(keycloak.users) == ["eski"]
