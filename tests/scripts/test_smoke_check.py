"""scripts/smoke_check.py betiğinin ağa ve Docker'a çıkmayan parçalarının testleri."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

SCRIPTS = Path(__file__).parents[2] / "scripts"


def _load_script() -> ModuleType:
    # Betik yanındaki keycloak_token'ı import ediyor. Doğrudan çalışınca scripts/
    # zaten yolda oluyor, testte onu ben ekliyorum.
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("smoke_check", SCRIPTS / "smoke_check.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


smoke_check = _load_script()


def _container(service: str, state: str, health: str = "", exit_code: int = 0) -> dict[str, Any]:
    return {
        "Service": service,
        "State": state,
        "Health": health,
        "ExitCode": exit_code,
        "Status": f"{state} {health}".strip(),
    }


def test_saglikli_ve_basariyla_kapanan_parcalar_sorun_sayilmaz() -> None:
    containers = [
        _container("chat", "running", "healthy"),
        _container("chat-worker", "running"),
        _container("chat-migrate", "exited"),
        _container("rabbitmq-setup", "exited"),
        _container("model-seed", "exited"),
        _container("litellm-keys", "exited"),
    ]
    one_shot = ["chat-migrate", "rabbitmq-setup", "model-seed", "litellm-keys"]
    expected = ["chat", "chat-worker", *one_shot]

    assert smoke_check.container_problems(containers, expected) == []


def test_sagliksiz_eksik_ve_hatayla_kapanan_parcalar_bulunur() -> None:
    containers = [
        _container("chat", "running", "unhealthy"),
        _container("chat-migrate", "exited", exit_code=1),
        _container("model", "exited"),
    ]
    expected = ["chat", "chat-migrate", "model", "usage"]

    problems = smoke_check.container_problems(containers, expected)

    assert [problem.split(":")[0].split()[0] for problem in problems] == [
        "chat",
        "chat-migrate",
        "model",
        "usage",
    ]
    assert problems[-1] == "usage açılmamış"


def test_traefik_hepsini_up_goruyorsa_sorun_yok() -> None:
    services = [
        {"name": f"{name}@file", "serverStatus": {f"http://{name}:8000": "UP"}}
        for name in ("account", "chat", "model")
    ]
    services.append({"name": "api@internal"})

    assert smoke_check.traefik_problems(services) == []


def test_traefik_down_ve_eksik_servisi_bildirir() -> None:
    services = [
        {"name": "account@file", "serverStatus": {"http://account:8000": "DOWN"}},
        {"name": "chat@file", "serverStatus": {"http://chat:8000": "UP"}},
    ]

    problems = smoke_check.traefik_problems(services)

    assert problems == ["account: {'http://account:8000': 'DOWN'}", "model Traefik'te yok"]


def test_json_cevap_servisten_duz_metin_traefikten_gelir() -> None:
    assert smoke_check.answered_by_service("application/json")
    assert smoke_check.answered_by_service("application/problem+json")
    assert not smoke_check.answered_by_service("text/plain")


def test_worker_kendi_kullanicisiyla_bagli_degilse_eksik_sayilir() -> None:
    connections = [
        {"user": name.removesuffix("-worker"), "client_properties": {"connection_name": name}}
        for name in smoke_check.WORKERS
    ]
    assert smoke_check.missing_workers(connections) == []

    connections[0]["user"] = "codit"
    del connections[1]

    assert smoke_check.missing_workers(connections) == list(smoke_check.WORKERS[:2])
