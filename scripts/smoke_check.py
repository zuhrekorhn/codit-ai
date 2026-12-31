"""Yerel ortamın ayağa kalktığını ve parçaların birbirini gördüğünü denetler.

Önce bütün profiller açılır:
    docker compose --profile "*" up -d --build --wait
Sonra (repo kökünden):
    uv run python scripts/smoke_check.py

Her kontrol bir satır yazar. Biri bile düşerse betik 1 koduyla kapanır.
Parolalar .env'den okunur, ekrana yazılmaz.
"""

import base64
import io
import json
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from keycloak_token import TOKEN_URL, read_env_value

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"
COMPOSE = ["docker", "compose", "--profile", "*"]

# Bir kez çalışıp kapanan parçalar. Bunlar için "Exited (0)" başarı demek.
ONE_SHOT_SUFFIX = "-migrate"
ONE_SHOT = {"rabbitmq-setup", "model-seed", "litellm-keys"}

TRAEFIK_API = "http://127.0.0.1:8081/api/http/services"
GATEWAY = "http://127.0.0.1:8000"
# Her servisin Traefik'te yönlendirilen bir yolu. Uç henüz yazılmamış olabilir,
# önemli olan cevabın Traefik'ten değil servisten gelmesi.
GATEWAY_PATHS = {"account": "/v1/me", "chat": "/v1/trial/conversations", "model": "/v1/models"}
RABBITMQ_API = "http://127.0.0.1:15672/api"
# RabbitMQ'ya sürekli bağlı duran süreçler. Bağlantı adları compose.yaml'daki ?name= değeri.
WORKERS = (
    "account-worker",
    "billing-worker",
    "chat-worker",
    "media-jobs-worker",
    "model-worker",
    "usage-worker",
)

# chat konteynerinin içinden, yani Docker ağından ulaşılması gereken adresler. Servislerin /ready
# ucu veritabanlarına ve Redis'e de ulaştıklarını gösterir.
IN_NETWORK_TARGETS = [
    "http://account:8000/ready",
    "http://chat:8000/ready",
    "http://media-jobs:8000/ready",
    "http://model:8000/ready",
    "http://usage:8000/ready",
    "http://litellm:4000/health/liveliness",
    "http://keycloak:8080/realms/codit/protocol/openid-connect/certs",
]
IN_NETWORK_PROBE = """
import json, sys, urllib.request
result = {}
for url in json.loads(sys.argv[1]):
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            result[url] = response.status
    except Exception as error:
        result[url] = str(getattr(error, "code", error))
print(json.dumps(result))
"""


class CheckError(Exception):
    """Kontrolün düştüğünü ve nedenini taşır."""


def container_problems(containers: list[dict[str, Any]], expected: list[str]) -> list[str]:
    """docker compose ps çıktısında beklenmeyen durumdaki parçaları döner."""
    by_service = {item["Service"]: item for item in containers}
    problems = []
    for name in expected:
        item = by_service.get(name)
        if item is None:
            problems.append(f"{name} açılmamış")
        elif name in ONE_SHOT or name.endswith(ONE_SHOT_SUFFIX):
            if item["State"] != "exited" or item["ExitCode"] != 0:
                problems.append(f"{name}: {item['Status']}")
        elif item["State"] != "running" or item.get("Health") not in ("", "healthy"):
            problems.append(f"{name}: {item['Status']}")
    return problems


def traefik_problems(services: list[dict[str, Any]]) -> list[str]:
    """Traefik'in GATEWAY_PATHS'teki servisleri UP görüp görmediğini denetler."""
    status = {item["name"].removesuffix("@file"): item.get("serverStatus", {}) for item in services}
    problems = []
    for name in GATEWAY_PATHS:
        servers = status.get(name)
        if not servers:
            problems.append(f"{name} Traefik'te yok")
        elif any(value != "UP" for value in servers.values()):
            problems.append(f"{name}: {servers}")
    return problems


def answered_by_service(content_type: str) -> bool:
    """Cevabın servisten mi geldiğini söyler.

    Traefik'in kendi hata cevapları (404, 502, 503) düz metindir.
    Servisler hata cevabını bile JSON döner (application/problem+json).
    """
    return content_type.startswith(("application/json", "application/problem+json"))


def _parse_ps(output: str) -> list[dict[str, Any]]:
    # Compose'un sürümüne göre çıktı tek bir dizi ya da satır başına bir nesnedir.
    output = output.strip()
    if output.startswith("["):
        items: list[dict[str, Any]] = json.loads(output)
        return items
    return [json.loads(line) for line in output.splitlines() if line]


def _run(args: list[str]) -> str:
    result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=False)  # noqa: S603
    if result.returncode != 0:
        raise CheckError(result.stderr.strip() or f"{' '.join(args)} başarısız")
    return result.stdout


def _get(url: str, headers: dict[str, str] | None = None) -> tuple[int, str, bytes]:
    request = urllib.request.Request(url, headers=headers or {})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310
            return response.status, response.headers.get_content_type(), response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers.get_content_type(), error.read()
    # URLError ve zaman aşımı (TimeoutError) ikisi de OSError'dır.
    except OSError as error:
        raise CheckError(f"{url} adresinden cevap alınamadı ({error})") from None


def check_containers() -> str:
    expected = _run([*COMPOSE, "config", "--services"]).split()
    containers = _parse_ps(_run([*COMPOSE, "ps", "-a", "--format", "json"]))
    problems = container_problems(containers, expected)
    if problems:
        raise CheckError(", ".join(problems))
    return f"{len(expected)} parça hazır"


def check_traefik() -> str:
    _, _, body = _get(TRAEFIK_API)
    problems = traefik_problems(json.loads(body))
    if problems:
        raise CheckError(", ".join(problems))
    return "account, chat ve model UP"


def check_gateway() -> str:
    for name, path in GATEWAY_PATHS.items():
        status, content_type, _ = _get(GATEWAY + path)
        if not answered_by_service(content_type):
            raise CheckError(f"{path} {name}'e ulaşmadı, Traefik {status} döndü")
    return "her yol kendi servisine ulaştı"


def check_in_network() -> str:
    args = [*COMPOSE, "exec", "-T", "chat", "python", "-c", IN_NETWORK_PROBE]
    result = json.loads(_run([*args, json.dumps(IN_NETWORK_TARGETS)]))
    failed = [f"{url} ({status})" for url, status in result.items() if status != 200]
    if failed:
        raise CheckError("ulaşılamadı: " + ", ".join(failed))
    return "dört servis hazır, chat LiteLLM'e ve Keycloak'a da ulaştı"


def check_service_token() -> str:
    secret = read_env_value(ENV_FILE, "KEYCLOAK_CHAT_CLIENT_SECRET")
    body = urllib.parse.urlencode(
        {"grant_type": "client_credentials", "client_id": "chat", "client_secret": secret}
    ).encode()
    try:
        with urllib.request.urlopen(TOKEN_URL, data=body, timeout=10) as response:  # noqa: S310
            json.load(response)["access_token"]
    except (OSError, KeyError) as error:
        raise CheckError(f"chat'in servis token'ı alınamadı ({error})") from None
    return "chat servis token'ı aldı"


def missing_workers(connections: list[dict[str, Any]]) -> list[str]:
    """Kendi RabbitMQ kullanıcısıyla (ör. chat-worker için chat) bağlı olmayan worker'lar."""
    found = {
        (item.get("client_properties", {}).get("connection_name"), item.get("user"))
        for item in connections
    }
    return [name for name in WORKERS if (name, name.removesuffix("-worker")) not in found]


def check_rabbitmq() -> str:
    password = read_env_value(ENV_FILE, "RABBITMQ_PASSWORD")
    auth = base64.b64encode(f"codit:{password}".encode()).decode()
    headers = {"Authorization": f"Basic {auth}"}
    _, _, body = _get(f"{RABBITMQ_API}/exchanges/%2F/codit.events", headers)
    if json.loads(body).get("name") != "codit.events":
        raise CheckError("codit.events exchange'i yok, rabbitmq-setup çalışmamış")
    _, _, body = _get(f"{RABBITMQ_API}/connections", headers)
    missing = missing_workers(json.loads(body))
    if missing:
        raise CheckError(f"RabbitMQ'ya kendi kullanıcısıyla bağlı değil: {', '.join(missing)}")
    return f"codit.events kurulu, {', '.join(WORKERS)} bağlı"


CHECKS: list[tuple[str, Callable[[], str]]] = [
    ("Konteynerler", check_containers),
    ("Traefik", check_traefik),
    ("Gateway", check_gateway),
    ("Docker ağı", check_in_network),
    ("Keycloak", check_service_token),
    ("RabbitMQ", check_rabbitmq),
]


def main() -> None:
    # Windows'ta çıktı bir dosyaya ya da Git Bash'e giderken Türkçe harfler bozulmasın.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    failed = 0
    for title, check in CHECKS:
        try:
            line = f"TAMAM  {title}: {check()}"
        except CheckError as error:
            failed += 1
            line = f"HATA   {title}: {error}"
        sys.stdout.write(line + "\n")
    sys.stdout.write(f"\n{len(CHECKS) - failed}/{len(CHECKS)} kontrol geçti.\n")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
