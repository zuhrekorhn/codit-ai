"""Servislerin az yetkili kullanıcılarını açan betiği geçici bir PostgreSQL'de dener (ADR 0008).

Betikler compose'daki gibi yalnızca okunur bağlanır. Konteyner test bitince silinir.
"""

import os
import re
import secrets
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
INIT = ROOT / "infra" / "postgres" / "init"
SCRIPT = "/docker-entrypoint-initdb.d/02-app-roles.sh"
SERVICES = sorted(path.parent.name for path in (ROOT / "services").glob("*/migrations"))
DATABASES = [name.replace("-", "_") for name in SERVICES]
COMPOSE = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
POSTGRES = COMPOSE["services"]["postgres"]


def _docker(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 (argümanlar bu dosyadan gelir)
        ["docker", *args],  # noqa: S607 (docker PATH'ten bulunur)
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        check=check,
    )


def _query(container: str, sql: str) -> str:
    return _docker("exec", container, "psql", "-U", "postgres", "-Atc", sql).stdout.strip()


def _login(container: str, role: str, password: str, database: str) -> bool:
    """Parolayla, ağ üzerinden. Konteynerin içinden parolasız girilebildiği için adresi önemli."""
    host = _docker("exec", container, "hostname", "-i").stdout.split()[0]
    url = f"postgresql://{role}:{password}@{host}/{database}"
    return _docker("exec", container, "psql", url, "-c", "SELECT 1", check=False).returncode == 0


@pytest.fixture(scope="module")
def container() -> Iterator[str]:
    """Boş kurulum. Parolalar değişkenin adından türer: CHAT_APP_DB_PASSWORD için aynı yazı."""
    name = f"test-app-roles-{secrets.token_hex(4)}"
    # Compose'un verdiği değişkenler verilir. Biri compose'da unutulursa betik düşer.
    variables = [f"--env={key}={key}" for key in POSTGRES["environment"]]
    try:
        _docker("version")
    except (OSError, subprocess.SubprocessError):
        if os.environ.get("CI"):
            raise
        pytest.skip("docker çalışmıyor")
    try:
        _docker(
            "run", "--detach", "--name", name, *variables,
            "--volume", f"{INIT}:/docker-entrypoint-initdb.d:ro", POSTGRES["image"],
        )  # fmt: skip
        deadline = time.monotonic() + 45
        # Betikler sürerken PostgreSQL ağdan bağlantı kabul etmez, -h bu yüzden var.
        while _docker("exec", name, "pg_isready", "-h", "127.0.0.1", check=False).returncode:
            assert time.monotonic() < deadline, _docker("logs", name).stderr[-2000:]
            time.sleep(0.3)
        yield name
    finally:
        _docker("rm", "--force", "--volumes", name, check=False)


def test_bos_kurulumda_her_servisin_kullanicisi_acilir(container: str) -> None:
    roles = _query(
        container, r"SELECT rolname FROM pg_roles WHERE rolname LIKE '%\_app' ORDER BY 1"
    )
    assert roles.split() == [f"{database}_app" for database in DATABASES]

    privileged = _query(
        container,
        r"SELECT rolname FROM pg_roles WHERE rolname LIKE '%\_app' AND (rolsuper OR rolcreatedb"
        " OR rolcreaterole OR rolreplication OR rolbypassrls OR NOT rolcanlogin)",
    )
    assert privileged == ""
    # Başka bir rolün üyesi olsaydı onun yetkilerini de kullanırdı.
    members = "SELECT count(*) FROM pg_auth_members WHERE member::regrole::text LIKE '%app'"
    assert _query(container, members) == "0"


def test_kullanici_yalnizca_kendi_veritabanina_baglanir(container: str) -> None:
    assert _login(container, "chat_app", "CHAT_APP_DB_PASSWORD", "chat")
    assert not _login(container, "chat_app", "yanlis", "chat")
    assert not _login(container, "chat_app", "CHAT_APP_DB_PASSWORD", "billing")


def test_betik_dolu_veritabaninda_elle_calisir_ve_parolayi_yeniler(container: str) -> None:
    _query(container, "DROP OWNED BY usage_app")
    _query(container, "REVOKE CONNECT ON DATABASE usage FROM usage_app")
    _query(container, "DROP ROLE usage_app")

    for password in ("USAGE_APP_DB_PASSWORD", "yeni"):
        _docker(
            "exec", f"--env=USAGE_APP_DB_PASSWORD={password}", container, "bash", SCRIPT
        )  # fmt: skip
        assert _login(container, "usage_app", password, "usage")


@pytest.mark.parametrize("service", SERVICES)
def test_migration_izinleri_betigin_actigi_kullaniciya_verir(service: str) -> None:
    env = (ROOT / "services" / service / "migrations" / "env.py").read_text(encoding="utf-8")

    assert re.findall(r'app_role="(\w+)"', env) == [f"{service.replace('-', '_')}_app"]
