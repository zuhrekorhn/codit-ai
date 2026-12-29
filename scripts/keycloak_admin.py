"""Çalışan Keycloak'ta iki adımlı girişi kurar, telefonunu kaybeden yöneticiyi sıfırlar.

Keycloak realm dosyasını yalnızca realm yokken okur. Bu betik dosyadaki giriş akışlarını var olan
realm'e ekler, kullanıcılar yerinde kalır. İkinci kez çalışınca yalnızca eksik olanı tamamlar.

Kullanım (repo kökünden):
    uv run python scripts/keycloak_admin.py update-login               # giriş akışlarını kurar
    uv run python scripts/keycloak_admin.py reset-phone ad@ornek.com   # telefonunu kaybeden
    uv run python scripts/keycloak_admin.py unlock ad@ornek.com        # yanlış koddan kilitlenen

Keycloak'ın yönetici parolası .env'deki KEYCLOAK_ADMIN_PASSWORD'dan okunur, ekrana yazılmaz.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import httpx2
from keycloak_token import read_env_value

ROOT = Path(__file__).resolve().parents[1]
REALM_FILE = ROOT / "infra" / "keycloak" / "realm" / "codit-realm.json"
KEYCLOAK_URL = "http://127.0.0.1:8080"
# Realm'in giriş ve kod kuralı alanları. Diğer ayarlara dokunulmaz.
LOGIN_SETTINGS = ("browserFlow", "resetCredentialsFlow")
CODE_POLICY_PREFIX = "otpPolicy"
# Bu istemcilerin akış bağı ve kademe ayarları dosyadan gelir.
CLIENT_ATTRIBUTES = ("acr.loa.map", "default.acr.values")
PHONE_ACTION = "CONFIGURE_TOTP"

Json = dict[str, Any]
# Akışın bir adımı: derinliği, adı, gerekliliği ve ayarı.
Step = tuple[int, str, str, dict[str, str]]


class Keycloak:
    """Keycloak'ın yönetim API'si. Beklenmeyen her cevapta anlaşılır bir hatayla durur."""

    def __init__(self, base_url: str, password: str) -> None:
        self._http = httpx2.Client(base_url=base_url, timeout=30)
        login = {"grant_type": "password", "client_id": "admin-cli", "username": "admin"}
        response = self._send(
            "POST",
            "/realms/master/protocol/openid-connect/token",
            data={**login, "password": password},
        )
        self._http.headers["Authorization"] = f"Bearer {response.json()['access_token']}"

    def call(self, method: str, path: str, body: Any = None, **params: str) -> Any:
        response = self._send(method, f"/admin/realms/codit{path}", json=body, params=params)
        if response.content:
            return response.json()
        # Yeni kaydın kimliği cevabın gövdesinde değil, adresinde yazar.
        return response.headers.get("Location", "").rsplit("/", 1)[-1]

    def _send(self, method: str, path: str, **request: Any) -> httpx2.Response:
        try:
            response = self._http.request(method, path, **request)
        except httpx2.TransportError:
            raise SystemExit(
                "Keycloak'a bağlanılamadı. Açmak için: docker compose --profile auth up -d"
            ) from None
        if response.is_error:
            # Adresin sorgusunda e-posta olabilir, bu yüzden yalnızca yol yazılır.
            detail = f"{method} {path} {response.status_code} {response.text[:300]}"
            raise SystemExit(f"Keycloak isteği reddetti: {detail}")
        return response


def wanted_steps(realm: Json, alias: str, level: int = 0) -> list[Step]:
    """Dosyadaki akışın bütün adımları, alt akışlar açılmış olarak."""
    flow = next(f for f in realm["authenticationFlows"] if f["alias"] == alias)
    configs = {c["alias"]: c["config"] for c in realm["authenticatorConfig"]}
    steps: list[Step] = []
    for execution in flow["authenticationExecutions"]:
        name = execution.get("flowAlias") or execution["authenticator"]
        config = configs.get(execution.get("authenticatorConfig"), {})
        steps.append((level, name, execution["requirement"], config))
        if execution["authenticatorFlow"]:
            steps += wanted_steps(realm, name, level + 1)
    return steps


def current_steps(keycloak: Keycloak, alias: str) -> list[Step]:
    """Çalışan realm'deki akışın adımları, dosyadakiyle karşılaştırılabilecek biçimde."""
    steps: list[Step] = []
    for execution in keycloak.call("GET", f"/authentication/flows/{alias}/executions"):
        is_flow = execution.get("authenticationFlow", False)
        name = execution["displayName"] if is_flow else execution["providerId"]
        config_id = execution.get("authenticationConfig")
        config = (
            keycloak.call("GET", f"/authentication/config/{config_id}")["config"]
            if config_id
            else {}
        )
        steps.append((execution["level"], name, execution["requirement"], config))
    return steps


def _create_flow(keycloak: Keycloak, realm: Json, alias: str) -> None:
    flow = next(f for f in realm["authenticationFlows"] if f["alias"] == alias)
    fields = ("alias", "description", "providerId", "topLevel", "builtIn")
    keycloak.call("POST", "/authentication/flows", {name: flow[name] for name in fields})
    _add_steps(keycloak, realm, flow)
    # Yeni adımın gerekliliği eklenirken verilemiyor, sonradan yazılıyor.
    path = f"/authentication/flows/{alias}/executions"
    for execution, step in zip(keycloak.call("GET", path), wanted_steps(realm, alias), strict=True):
        keycloak.call("PUT", path, {**execution, "requirement": step[2]})


def _add_steps(keycloak: Keycloak, realm: Json, flow: Json) -> None:
    flows = {f["alias"]: f for f in realm["authenticationFlows"]}
    configs = {c["alias"]: c for c in realm["authenticatorConfig"]}
    path = f"/authentication/flows/{flow['alias']}/executions"
    for execution in flow["authenticationExecutions"]:
        if execution["authenticatorFlow"]:
            child = flows[execution["flowAlias"]]
            body = {"alias": child["alias"], "description": child["description"]}
            keycloak.call("POST", f"{path}/flow", {**body, "type": "basic-flow"})
            _add_steps(keycloak, realm, child)
            continue
        step_id = keycloak.call(
            "POST", f"{path}/execution", {"provider": execution["authenticator"]}
        )
        if name := execution.get("authenticatorConfig"):
            keycloak.call("POST", f"/authentication/executions/{step_id}/config", configs[name])


def _ensure_flow(keycloak: Keycloak, realm: Json, alias: str) -> bool:
    """Akış yoksa kurar. Yarım kalmışsa silip yeniden kurar. Bir şey değiştiyse True döner."""
    existing = {f["alias"]: f["id"] for f in keycloak.call("GET", "/authentication/flows")}
    if alias in existing:
        if current_steps(keycloak, alias) == wanted_steps(realm, alias):
            return False
        if alias in _bound_flows(keycloak, existing):
            raise SystemExit(
                f"{alias} akışı dosyadakinden farklı ve şu an kullanılıyor. Kimse dışarıda "
                "kalmasın diye değiştirmedim. infra/README.md'deki Keycloak bölümüne bak."
            )
        keycloak.call("DELETE", f"/authentication/flows/{existing[alias]}")
    _create_flow(keycloak, realm, alias)
    if current_steps(keycloak, alias) != wanted_steps(realm, alias):
        raise SystemExit(f"{alias} akışı dosyadaki gibi kurulamadı, giriş ayarları değişmedi.")
    return True


def _bound_flows(keycloak: Keycloak, existing: dict[str, str]) -> set[str]:
    """Realm'in ya da bir istemcinin şu an kullandığı akışlar."""
    settings = keycloak.call("GET", "")
    by_id = {flow_id: alias for alias, flow_id in existing.items()}
    bound = {str(settings[name]) for name in LOGIN_SETTINGS}
    for client in keycloak.call("GET", "/clients"):
        overrides = client.get("authenticationFlowBindingOverrides") or {}
        bound |= {by_id[flow_id] for flow_id in overrides.values() if flow_id in by_id}
    return bound


def _bind_clients(keycloak: Keycloak, realm: Json) -> None:
    """İstemcinin akış bağı kimlikle yazılır, kimlik de her realm'de farklıdır."""
    in_file = {f["id"]: f["alias"] for f in realm["authenticationFlows"]}
    live = {f["alias"]: f["id"] for f in keycloak.call("GET", "/authentication/flows")}
    for wanted in realm["clients"]:
        overrides = wanted.get("authenticationFlowBindingOverrides")
        if not overrides:
            continue
        (client,) = keycloak.call("GET", "/clients", clientId=wanted["clientId"])
        client["authenticationFlowBindingOverrides"] = {
            kind: live[in_file[flow_id]] for kind, flow_id in overrides.items()
        }
        attributes = wanted.get("attributes", {})
        client["attributes"] |= {n: attributes[n] for n in CLIENT_ATTRIBUTES if n in attributes}
        keycloak.call("PUT", f"/clients/{client['id']}", client)


def _enable_phone_setup(keycloak: Keycloak, realm: Json) -> None:
    (action,) = [a for a in realm["requiredActions"] if a["alias"] == PHONE_ACTION]
    registered = {a["alias"] for a in keycloak.call("GET", "/authentication/required-actions")}
    if PHONE_ACTION not in registered:
        body = {"providerId": action["providerId"], "name": action["name"]}
        keycloak.call("POST", "/authentication/register-required-action", body)
    keycloak.call("PUT", f"/authentication/required-actions/{PHONE_ACTION}", action)


def update_login(keycloak: Keycloak, realm: Json) -> list[str]:
    """Dosyadaki giriş akışlarını kurar ve bağlar. Yeni kurulan akışların adını döner."""
    aliases = [f["alias"] for f in realm["authenticationFlows"] if f["topLevel"]]
    created = [alias for alias in aliases if _ensure_flow(keycloak, realm, alias)]
    # Önce bütün akışlar hazır olur, sonra bağlanır. Yarıda kalırsa eski giriş çalışmayı sürdürür.
    policy = {k: v for k, v in realm.items() if k.startswith(CODE_POLICY_PREFIX)}
    login = {name: realm[name] for name in LOGIN_SETTINGS}
    keycloak.call("PUT", "", {**policy, **login})
    # Telefon ekleme bu iki akıştan sonra açılır. Onlar bağlanmadan açılsaydı parolayı bilen biri
    # yöneticinin hesabına kendi telefonunu ekleyebilirdi. Panel ise ondan hemen sonra bağlanır,
    # çünkü telefonu olmayan yönetici ancak telefon ekleme açıksa girebilir.
    _enable_phone_setup(keycloak, realm)
    _bind_clients(keycloak, realm)
    return created


def _user_id(keycloak: Keycloak, email: str) -> str:
    users = keycloak.call("GET", "/users", exact="true", email=email)
    if len(users) != 1:
        raise SystemExit("Bu e-postayla bir hesap bulunamadı.")
    return str(users[0]["id"])


def reset_phone(keycloak: Keycloak, email: str) -> int:
    """Hesabın telefonlarını ve parolasını siler, oturumlarını kapatır. Silinen telefonu sayar.

    Parola da silinir, çünkü telefon silinince parolayı bilen ilk kişi kendi telefonunu
    tanıtabilirdi. Yeni parola yalnızca e-postaya gelen bağlantıyla konur.
    """
    path = f"/users/{_user_id(keycloak, email)}"
    credentials = keycloak.call("GET", f"{path}/credentials")
    phones = [c for c in credentials if c["type"] == "otp"]
    # Önce parola silinir. Betik yarıda kalırsa hesap korumasız değil, kapalı kalır.
    for credential in sorted(credentials, key=lambda c: c["type"] != "password"):
        if credential["type"] in ("password", "otp"):
            keycloak.call("DELETE", f"{path}/credentials/{credential['id']}")
    keycloak.call("POST", f"{path}/logout")
    return len(phones)


def unlock(keycloak: Keycloak, email: str) -> None:
    """Art arda yanlış parola ya da kod girildiği için kilitlenen hesabı açar."""
    user_id = _user_id(keycloak, email)
    keycloak.call("DELETE", f"/attack-detection/brute-force/users/{user_id}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Yöneticinin iki adımlı girişini yönetir.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("update-login", help="realm dosyasındaki giriş akışlarını kurar")
    for name, text in (
        ("reset-phone", "telefonunu kaybeden yöneticinin telefonunu ve parolasını siler"),
        ("unlock", "yanlış denemeden kilitlenen hesabı açar"),
    ):
        commands.add_parser(name, help=text).add_argument("email")
    args = parser.parse_args()

    password = read_env_value(ROOT / ".env", "KEYCLOAK_ADMIN_PASSWORD")
    keycloak = Keycloak(KEYCLOAK_URL, password)
    if args.command == "update-login":
        created = update_login(keycloak, json.loads(REALM_FILE.read_text(encoding="utf-8")))
        message = f"Giriş ayarları güncel. Yeni kurulan akışlar: {', '.join(created) or 'yok'}."
    elif args.command == "reset-phone":
        count = reset_phone(keycloak, args.email)
        message = (
            f"{count} telefon ve parola silindi, oturumlar kapatıldı. Yönetici giriş sayfasında "
            "'Parolanı mı unuttun?' bağlantısıyla yeni parola koyup telefonunu tanıtmalı."
        )
    else:
        unlock(keycloak, args.email)
        message = "Hesabın kilidi açıldı."
    sys.stdout.write(message + "\n")


if __name__ == "__main__":
    main()
