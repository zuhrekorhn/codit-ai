"""Gerçek Keycloak denemelerinin ortak parçaları: geçici konteyner, realm dosyası ve hesaplar."""

import json
import re
import socket
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx2
import yaml
from keycloak_admin import Keycloak
from login_browser import CLIENT_SECRET, LoginBrowser

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "infra" / "keycloak"
ADMIN_PASSWORD = "deneme-yonetici-parolasi"
PASSWORD = "deneme-uye-parolasi"
ADMIN, MEMBER = "admin@codit.test", "kullanici@codit.test"
# İki adımlı girişle gelen ayarlar. Bunlar çıkınca realm, güncellenmemiş eski haline döner.
LOGIN_KEYS = ("authenticationFlows", "authenticatorConfig", "browserFlow", "resetCredentialsFlow")

# Yönetici olay kaydını açan ayarlar.
EVENT_KEYS = ("adminEventsEnabled", "adminEventsDetailsEnabled")


def docker(*args: str) -> str:
    command = ["docker", *args]
    return subprocess.run(  # noqa: S603 - argümanlar bu dosyadan gelir
        command, check=True, capture_output=True, text=True, encoding="utf-8"
    ).stdout.strip()


def image_of(service: str) -> str:
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    return str(compose["services"][service]["image"])


@dataclass(frozen=True)
class Server:
    url: str
    mail_url: str
    admin: Keycloak

    def browser(self) -> LoginBrowser:
        return LoginBrowser(self.url)

    def user_id(self, email: str) -> str:
        (user,) = self.admin.call("GET", "/users", exact="true", email=email)
        return str(user["id"])

    def as_account(self) -> httpx2.Client:
        """account servisinin Keycloak'a bağlandığı istemci, kendi yetkileriyle."""
        response = httpx2.post(
            f"{self.url}/realms/codit/protocol/openid-connect/token",
            data={
                "grant_type": "client_credentials",
                "client_id": "account-service",
                "client_secret": CLIENT_SECRET,
            },
        )
        token = response.raise_for_status().json()["access_token"]
        return httpx2.Client(
            base_url=f"{self.url}/admin/realms/codit",
            headers={"Authorization": f"Bearer {token}"},
        )

    def phones(self, email: str) -> int:
        credentials = self.admin.call("GET", f"/users/{self.user_id(email)}/credentials")
        return sum(c["type"] == "otp" for c in credentials)

    def newest_mail_link(self) -> str:
        """Son gelen e-postadaki Keycloak bağlantısı. E-posta birkaç yüz milisaniyede düşer."""
        for _ in range(40):
            messages = httpx2.get(f"{self.mail_url}/api/v1/messages").json()["messages"]
            if messages:
                message = httpx2.get(f"{self.mail_url}/api/v1/message/{messages[0]['ID']}").json()
                httpx2.delete(f"{self.mail_url}/api/v1/messages")
                link = re.search(rf"{re.escape(self.url)}\S+", message["Text"])
                assert link, "e-postada bağlantı yok"
                return link[0]
            time.sleep(0.25)
        raise AssertionError("e-posta gelmedi")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def wait_until_ready(url: str) -> None:
    for _ in range(120):
        try:
            if httpx2.get(url).is_success:
                return
        except httpx2.TransportError:
            pass
        time.sleep(1)
    raise AssertionError("Keycloak iki dakikada açılmadı")


def realm_file() -> dict[str, Any]:
    """Realm dosyası ve test kullanıcıları, yer tutucuları doldurulmuş halde."""
    values = {
        "KEYCLOAK_DEV_CLIENT_ENABLED": "true",
        "KEYCLOAK_TEST_USER_PASSWORD": PASSWORD,
        "KEYCLOAK_SMTP_HOST": "127.0.0.1",
        "KEYCLOAK_SMTP_PORT": "1025",
        "KEYCLOAK_SMTP_FROM": "codit@codit.test",
        "KEYCLOAK_SMTP_AUTH": "false",
        "KEYCLOAK_SMTP_USER": "",
        "KEYCLOAK_SMTP_PASSWORD": "",
        "KEYCLOAK_SMTP_SSL": "false",
        "KEYCLOAK_SMTP_STARTTLS": "false",
        "WEB_URL": "http://localhost:3000",
        "ADMIN_URL": "http://localhost:3002",
    }

    def read(path: Path) -> dict[str, Any]:
        text = path.read_text(encoding="utf-8")
        filled = re.sub(r"\$\{([A-Z_]+)\}", lambda m: values.get(m[1], CLIENT_SECRET), text)
        return dict(json.loads(filled))

    realm = read(INFRA / "realm" / "codit-realm.json")
    realm["users"] += read(INFRA / "dev" / "codit-users-0.json")["users"]
    return realm


def old_realm_file() -> dict[str, Any]:
    """İki adımlı girişten ve yönetici listesinden önce, başka adreslerle yüklenmiş bir realm."""
    text = json.dumps(realm_file()).replace("http://localhost:", "http://eski-adres.test:")
    realm = {k: v for k, v in json.loads(text).items() if k not in LOGIN_KEYS + EVENT_KEYS}
    del realm["attributes"]["adminEventsExpiration"]
    realm["smtpServer"] = {"host": "eski-posta.test", "from": "eski@codit.test"}
    realm["requiredActions"] = [
        a for a in realm["requiredActions"] if a["alias"] != "CONFIGURE_TOTP"
    ]
    for client in realm["clients"]:
        client.pop("authenticationFlowBindingOverrides", None)
        for name in ("acr.loa.map", "default.acr.values"):
            client.get("attributes", {}).pop(name, None)
    for mapping in realm["clientScopeMappings"]["realm-management"]:
        mapping["roles"] = ["manage-users"]
    for user in realm["users"]:
        if user.get("serviceAccountClientId") == "account-service":
            user["clientRoles"] = {"realm-management": ["manage-users"]}
    return realm


def load_realm(server: Server, realm: dict[str, Any]) -> None:
    http = httpx2.Client(base_url=server.url, timeout=60)
    token = http.post(
        "/realms/master/protocol/openid-connect/token",
        data={
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": "admin",
            "password": ADMIN_PASSWORD,
        },
    ).json()["access_token"]
    http.headers["Authorization"] = f"Bearer {token}"
    http.delete("/admin/realms/codit")
    http.post("/admin/realms", json=realm).raise_for_status()
