"""Çalışan Keycloak'ı realm dosyasına uydurur, ilk yöneticiyi açar, telefonu sıfırlar.

Keycloak realm dosyasını yalnızca realm yokken okur. Bu betik dosyadaki giriş akışlarını var olan
realm'e ekler, kullanıcılar yerinde kalır. İkinci kez çalışınca yalnızca eksik olanı tamamlar.

Kullanım (repo kökünden):
    uv run python scripts/keycloak_admin.py update-settings            # adresler, e-posta, kayıt
    uv run python scripts/keycloak_admin.py update-login               # giriş akışlarını kurar
    uv run python scripts/keycloak_admin.py update-permissions         # account'un yetkileri
    uv run python scripts/keycloak_admin.py grant-admin ad@ornek.com   # üyeyi yönetici yapar
    uv run python scripts/keycloak_admin.py reset-phone ad@ornek.com   # telefonunu kaybeden
    uv run python scripts/keycloak_admin.py unlock ad@ornek.com        # yanlış koddan kilitlenen

Keycloak'ın yönetici parolası .env'deki KEYCLOAK_ADMIN_PASSWORD'dan okunur, ekrana yazılmaz.
Keycloak başka bir adresteyse KEYCLOAK_URL ortam değişkenine yazılır.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx2
from keycloak_token import read_env_value

ROOT = Path(__file__).resolve().parents[1]
REALM_FILE = ROOT / "infra" / "keycloak" / "realm" / "codit-realm.json"
DEFAULT_URL = "http://127.0.0.1:8080"
# Dosyadaki yer tutucu, ör. ${WEB_URL}. Küçük harfliler (${username}) Keycloak'ın kendi metinleri.
PLACEHOLDER = re.compile(r"\$\{([A-Z_]+)\}")
EVENT_SETTINGS = ("adminEventsEnabled", "adminEventsDetailsEnabled")
EVENT_EXPIRATION = "adminEventsExpiration"
ADDRESS_FIELDS = ("baseUrl", "redirectUris")
PROFILE_PROVIDER = "org.keycloak.userprofile.UserProfileProvider"
PROFILE_ACTION = "VERIFY_PROFILE"
# Realm'in giriş ve kod kuralı alanları. Diğer ayarlara dokunulmaz.
LOGIN_SETTINGS = ("browserFlow", "resetCredentialsFlow")
CODE_POLICY_PREFIX = "otpPolicy"
# Bu istemcilerin akış bağı ve kademe ayarları dosyadan gelir.
CLIENT_ATTRIBUTES = ("acr.loa.map", "default.acr.values")
PHONE_ACTION = "CONFIGURE_TOTP"
ADMIN_ROLE = "admin"
# account'un Keycloak istemcisi ve yetkilerinin tanımlı olduğu hazır istemci.
ACCOUNT_CLIENT = "account-service"
PERMISSIONS_CLIENT = "realm-management"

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


def container_settings() -> dict[str, str]:
    """Keycloak konteynerine verilen ayarlar. Varsayılanları tek yerde, compose.yaml'da kalır."""
    command = ["docker", "compose", "--profile", "auth", "config", "--format", "json", "keycloak"]
    result = subprocess.run(  # noqa: S603 - komut sabit
        command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=False
    )
    if result.returncode:
        raise SystemExit(f"Keycloak'ın ayarları okunamadı: {result.stderr.strip()[-300:]}")
    environment = json.loads(result.stdout)["services"]["keycloak"]["environment"]
    # compose değerdeki $ işaretini çıktıda iki kez yazar.
    return {name: (value or "").replace("$$", "$") for name, value in environment.items()}


def fill(value: Any, settings: dict[str, str]) -> Any:
    """Dosyadaki yer tutucuları doldurur. Keycloak bunu yalnızca realm'i ilk yüklerken yapar."""
    if isinstance(value, dict):
        return {name: fill(item, settings) for name, item in value.items()}
    if isinstance(value, list):
        return [fill(item, settings) for item in value]
    if not isinstance(value, str):
        return value
    if missing := set(PLACEHOLDER.findall(value)) - settings.keys():
        raise SystemExit(f"Realm dosyasındaki şu ayarların değeri yok: {', '.join(missing)}")
    return PLACEHOLDER.sub(lambda match: settings[match[1]], value)


def update_settings(keycloak: Keycloak, realm: Json) -> list[str]:
    """Adresleri, e-posta hesabını, olay kaydını ve kayıt formunu dosyadaki hale getirir.

    realm'in yer tutucuları dolu olmalı. Değişen ayarların adını döner.
    """
    # Hepsi yazmadan önce okunur. Bir istemci eksikse yarısı uygulanmış bir realm kalmaz.
    clients = _moved_clients(keycloak, realm)
    changed = _update_realm(keycloak, realm)
    for client in clients:
        keycloak.call("PUT", f"/clients/{client['id']}", client)
        changed.append(f"{client['clientId']} adresleri")
    if _update_profile(keycloak, realm):
        changed.append("kayıt formu")
    return changed


def _moved_clients(keycloak: Keycloak, realm: Json) -> list[Json]:
    """Adresi dosyadakinden farklı olan istemciler, yeni adresleriyle."""
    moved = []
    for wanted in realm["clients"]:
        if "baseUrl" not in wanted:
            continue
        found = keycloak.call("GET", "/clients", clientId=wanted["clientId"])
        if not found:
            raise SystemExit(
                f"Keycloak'ta {wanted['clientId']} istemcisi yok, hiçbir şey değişmedi. "
                "Nasıl ekleneceği infra/README.md'deki Keycloak bölümünde."
            )
        updated = found[0] | {name: wanted[name] for name in ADDRESS_FIELDS}
        if updated != found[0]:
            moved.append(updated)
    return moved


def _update_realm(keycloak: Keycloak, realm: Json) -> list[str]:
    live = keycloak.call("GET", "")
    mail = realm["smtpServer"]
    events = {name: realm[name] for name in EVENT_SETTINGS}
    # Gönderilmeyen özellik silinir, bu yüzden diğerleri de gönderilir.
    attributes = live["attributes"] | {EVENT_EXPIRATION: realm["attributes"][EVENT_EXPIRATION]}
    changed = []
    if _without_password(live["smtpServer"]) != _without_password(mail):
        changed.append("e-posta")
    if live | events | {"attributes": attributes} != live:
        changed.append("yönetici olay kaydı")
    # Keycloak kayıtlı parolayı göstermez. Değişip değişmediği bilinmediği için hep yazılır.
    if changed or mail["password"]:
        keycloak.call("PUT", "", {"smtpServer": mail, "attributes": attributes, **events})
    return changed


def _without_password(mail: Json) -> Json:
    return {name: value for name, value in mail.items() if name != "password" and value}


def _update_profile(keycloak: Keycloak, realm: Json) -> bool:
    """Kayıt formunun alanları. Onay metinlerinin bağlantıları da burada."""
    (provider,) = realm["components"][PROFILE_PROVIDER]
    wanted = json.loads(provider["config"]["kc.user.profile.config"][0])
    if keycloak.call("GET", "/users/profile") == wanted:
        return False
    # Bu adım açık kalırsa eski üyelerden girişte kayıt formundaki onaylar istenir.
    (action,) = [a for a in realm["requiredActions"] if a["alias"] == PROFILE_ACTION]
    keycloak.call("PUT", f"/authentication/required-actions/{PROFILE_ACTION}", action)
    keycloak.call("PUT", "/users/profile", wanted)
    return True


def update_permissions(keycloak: Keycloak, realm: Json) -> list[str]:
    """account'un eksik yetkilerini dosyadan ekler, eklediklerini döner. Fazlasına dokunmaz."""
    (account,) = keycloak.call("GET", "/clients", clientId=ACCOUNT_CLIENT)
    (management,) = keycloak.call("GET", "/clients", clientId=PERMISSIONS_CLIENT)
    service_user = keycloak.call("GET", f"/clients/{account['id']}/service-account-user")
    # Yetki hesaba verilir, istemcinin token'ına yazılması için kapsamına da eklenir.
    granted = f"/users/{service_user['id']}/role-mappings/clients/{management['id']}"
    in_token = f"/clients/{account['id']}/scope-mappings/clients/{management['id']}"
    (wanted,) = [
        user["clientRoles"][PERMISSIONS_CLIENT]
        for user in realm["users"]
        if user.get("serviceAccountClientId") == ACCOUNT_CLIENT
    ]
    added = set()
    for path in (granted, in_token):
        existing = {role["name"] for role in keycloak.call("GET", path)}
        for name in set(wanted) - existing:
            role = keycloak.call("GET", f"/clients/{management['id']}/roles/{name}")
            keycloak.call("POST", path, [role])
            added.add(name)
    return sorted(added)


def _user(keycloak: Keycloak, email: str) -> Json:
    users: list[Json] = keycloak.call("GET", "/users", exact="true", email=email)
    if len(users) != 1:
        raise SystemExit("Bu e-postayla bir hesap bulunamadı.")
    return users[0]


def reset_phone(keycloak: Keycloak, email: str) -> int:
    """Hesabın parolasını ve telefonlarını siler, oturumlarını kapatır. Silinen telefonu sayar.

    Parola da silinir, çünkü telefon silinince parolayı bilen ilk kişi kendi telefonunu
    tanıtabilirdi. Yeni parola yalnızca e-postaya gelen bağlantıyla konur.
    """
    path = f"/users/{_user(keycloak, email)['id']}"
    # Önce parola silinir. Betik yarıda kalırsa hesap korumasız değil, kapalı kalır.
    _delete_credentials(keycloak, path, "password")
    # Oturum telefondan önce kapanır. Yoksa açık oturumu olan biri, telefon silinince hemen
    # kendi telefonunu tanıtabilirdi.
    keycloak.call("POST", f"{path}/logout")
    return _delete_credentials(keycloak, path, "otp")


def _delete_credentials(keycloak: Keycloak, path: str, kind: str) -> int:
    found = [c for c in keycloak.call("GET", f"{path}/credentials") if c["type"] == kind]
    for credential in found:
        keycloak.call("DELETE", f"{path}/credentials/{credential['id']}")
    return len(found)


def grant_admin(keycloak: Keycloak, email: str) -> bool:
    """Siteye girmiş bir üyeyi yönetici yapar. Zaten yöneticiyse bir şey silmez, False döner.

    Parolası ve telefonu silinir, çünkü eski parolasını bilen biri panele ondan önce girip kendi
    telefonunu tanıtabilirdi. Rol en son verilir, yarıda kalırsa kişi yönetici olmaz.
    """
    user = _user(keycloak, email)
    path = f"/users/{user['id']}/role-mappings/realm"
    if any(role["name"] == ADMIN_ROLE for role in keycloak.call("GET", path)):
        return False
    if not user["enabled"]:
        raise SystemExit("Bu hesap kapalı, engellenmiş ya da silinmiş olabilir.")
    if not user["emailVerified"]:
        raise SystemExit("Bu kişi e-postasını doğrulamamış.")
    # uid'yi account ilk girişte yazar. Onsuz panel açılmaz.
    if not user.get("attributes", {}).get("uid"):
        raise SystemExit("Bu kişi siteye henüz hiç girmemiş. Önce siteye bir kez girmeli.")
    reset_phone(keycloak, email)
    keycloak.call("POST", path, [keycloak.call("GET", f"/roles/{ADMIN_ROLE}")])
    return True


def unlock(keycloak: Keycloak, email: str) -> None:
    """Art arda yanlış parola ya da kod girildiği için kilitlenen hesabı açar."""
    user = _user(keycloak, email)
    keycloak.call("DELETE", f"/attack-detection/brute-force/users/{user['id']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Keycloak'taki yöneticileri ve girişi yönetir.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("update-settings", help="adresleri, e-postayı ve olay kaydını uygular")
    commands.add_parser("update-login", help="realm dosyasındaki giriş akışlarını kurar")
    commands.add_parser("update-permissions", help="account'un eksik Keycloak yetkilerini ekler")
    for name, text in (
        ("grant-admin", "siteye girmiş bir üyeyi yönetici yapar"),
        ("reset-phone", "telefonunu kaybeden yöneticinin telefonunu ve parolasını siler"),
        ("unlock", "yanlış denemeden kilitlenen hesabı açar"),
    ):
        commands.add_parser(name, help=text).add_argument("email")
    args = parser.parse_args()

    password = read_env_value(ROOT / ".env", "KEYCLOAK_ADMIN_PASSWORD")
    keycloak = Keycloak(os.environ.get("KEYCLOAK_URL") or DEFAULT_URL, password)
    sys.stdout.write(_run(keycloak, args) + "\n")


def _run(keycloak: Keycloak, args: argparse.Namespace) -> str:
    """Komutu çalıştırır, ekrana yazılacak cümleyi döner."""
    realm = json.loads(REALM_FILE.read_text(encoding="utf-8"))
    if args.command == "update-settings":
        changed = update_settings(keycloak, fill(realm, container_settings()))
        return f"Ayarlar güncel. Değişenler: {', '.join(changed) or 'yok'}."
    if args.command == "update-login":
        created = update_login(keycloak, realm)
        return f"Giriş ayarları güncel. Yeni kurulan akışlar: {', '.join(created) or 'yok'}."
    if args.command == "update-permissions":
        added = update_permissions(keycloak, realm)
        return f"Yetkiler güncel. Yeni eklenenler: {', '.join(added) or 'yok'}."
    if args.command == "grant-admin":
        if not grant_admin(keycloak, args.email):
            return "Bu kişi zaten yönetici, hiçbir şey değişmedi."
        return (
            "Kişi yönetici oldu. Eski parolası ve telefonu silindi. Giriş sayfasında 'Parolanı mı "
            "unuttun?' bağlantısıyla yeni parola koyup panelde telefonunu tanıtmalı."
        )
    if args.command == "reset-phone":
        count = reset_phone(keycloak, args.email)
        return (
            f"{count} telefon ve parola silindi, oturumlar kapatıldı. Yönetici giriş sayfasında "
            "'Parolanı mı unuttun?' bağlantısıyla yeni parola koyup telefonunu tanıtmalı."
        )
    unlock(keycloak, args.email)
    return "Hesabın kilidi açıldı."


if __name__ == "__main__":
    main()
