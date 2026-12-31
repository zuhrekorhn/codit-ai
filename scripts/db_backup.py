"""Veritabanlarının ve dosyaların yedeğini alır, yedeği boş bir ortama geri yükler.

Kullanım (repo kökünden):
    uv run python scripts/db_backup.py backup              # backups/<tarih> klasörüne yazar
    uv run python scripts/db_backup.py restore <klasör>    # servisler kapalıyken

Yedekte kişisel veri var, ana anahtarlar yok. Geri yüklemenin adımları infra/README.md'de.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import IO

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FOLDER = ROOT / "backups"
MANIFEST = "manifest.json"
FILES = "files.tar"
# Dosyaları media-jobs'un imajı kopyalar, deponun adresi ve anahtarı onda.
COPY_FILES = ("python", "-m", "media_jobs_service.files_copy")
# Yedek alma sırası. Olayları dinleyen servis, gönderenden önce gelir. Böylece ikisinin arasında
# gönderilen olay gönderenin yedeğinde bulunur ve geri yüklemeden sonra yeniden gider.
DATABASES = ("usage", "billing", "media_jobs", "chat", "model", "account", "keycloak", "litellm")
MIGRATED = ("account", "billing", "chat", "media-jobs", "model", "usage")
# Dinleyen servis işlediği olayın kimliğini 90 gün saklar, daha eskisini ikinci kez işlerdi.
REPLAY_DAYS = 80
STORES = {"postgres", "storage"}
APP_ROLES_SCRIPT = "/docker-entrypoint-initdb.d/02-app-roles.sh"

# Servisler olayı gönderdi sanıyor, ama dinleyenin yedeği o olaydan önce alınmış olabilir.
# Dinleyen, işlediği olayı kimliğinden tanır ve atlar.
REPLAY = f"""
UPDATE tbl_outbox SET published_at = NULL, attempts = 0, next_attempt_at = now()
WHERE published_at > now() - interval '{REPLAY_DAYS} days'
"""  # noqa: S608 (değer bu dosyadan gelir)
TABLE_COUNT = "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'"


class Container:
    """Bir konteynerin içinde komut çalıştırır."""

    def __init__(self, prefix: Sequence[str]) -> None:
        self._prefix = list(prefix)

    def run(
        self, *command: str, stdin: IO[bytes] | None = None, stdout: IO[bytes] | None = None
    ) -> bytes:
        result = subprocess.run(  # noqa: S603 (komutlar bu dosyadan gelir)
            [*self._prefix, *command],
            cwd=ROOT,
            stdin=stdin or subprocess.DEVNULL,
            stdout=stdout or subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        if result.returncode:
            error = result.stderr.decode(errors="replace").strip()[-500:]
            raise SystemExit(f"{command[0]} başarısız oldu: {error}")
        return result.stdout or b""


class Postgres(Container):
    """İçeriden bağlanan yöneticiye parola sorulmaz."""

    def sql(self, database: str, query: str) -> str:
        options = ("-U", "postgres", "-d", database, "-v", "ON_ERROR_STOP=1", "-qAt")
        return self.run("psql", *options, "-c", query).decode().strip()


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def backup(postgres: Postgres, files: Container, folder: Path, release: str) -> Path:
    """Yedeği yeni bir klasöre yazar. manifest.json en son yazılır, yoksa yedek yarım demektir."""
    created_at = datetime.now(UTC)
    target = folder / f"{created_at:%Y%m%dT%H%M%SZ}"
    # Yedekte kişisel veri var, sunucuda yalnızca yedeği alan kullanıcı okuyabilir.
    target.mkdir(mode=0o700, parents=True)
    checksums = {}
    for database in DATABASES:
        path = target / f"{database}.dump"
        with path.open("wb") as file:
            postgres.run("pg_dump", "-U", "postgres", "--format=custom", database, stdout=file)
        checksums[path.name] = _sha256(path)
    # Dosyalar veritabanından sonra kopyalanır. Ters sırada, arada yazılan görselin kaydı yedekte
    # olur ama kendisi olmazdı.
    with (target / FILES).open("wb") as file:
        files.run(*COPY_FILES, "save", stdout=file)
    checksums[FILES] = _sha256(target / FILES)
    manifest = {
        "created_at": created_at.isoformat(),
        "release": release,
        "postgres": postgres.sql("postgres", "SHOW server_version"),
        "sha256": checksums,
    }
    text = json.dumps(manifest, indent=2, ensure_ascii=False)
    (target / MANIFEST).write_text(text + "\n", encoding="utf-8")
    return target


def restore(
    postgres: Postgres, files: Container, source: Path, migrate: Callable[[str], None]
) -> None:
    """Dosyaları, kullanıcıları ve veritabanlarını geri getirir, olayları yeniden göndertir."""
    _check_files(source)
    for database in DATABASES:
        if postgres.sql(database, TABLE_COUNT) != "0":
            raise SystemExit(f"{database} veritabanı boş değil, üstüne yazmıyorum.")

    # Depoya ulaşılamazsa veritabanları hâlâ boştur, komut yeniden çalıştırılabilir.
    _say("dosyalar yükleniyor")
    with (source / FILES).open("rb") as file:
        files.run(*COPY_FILES, "load", stdin=file)
    # Sahip kullanıcıları ve boş veritabanlarını PostgreSQL ilk açılışında kendisi açar.
    postgres.run("bash", APP_ROLES_SCRIPT)
    for database in DATABASES:
        _say(f"{database} yükleniyor")
        with (source / f"{database}.dump").open("rb") as file:
            options = ("--exit-on-error", "--single-transaction")
            postgres.run("pg_restore", "-U", "postgres", "-d", database, *options, stdin=file)
    for service in MIGRATED:
        _say(f"{service} migration'ları çalışıyor")
        migrate(service)
    for database in DATABASES:
        if postgres.sql(database, "SELECT to_regclass('public.tbl_outbox') IS NOT NULL") == "t":
            postgres.sql(database, REPLAY)


def _check_files(source: Path) -> None:
    if not (source / MANIFEST).is_file():
        raise SystemExit(f"{source} klasöründe {MANIFEST} yok, yedek yarım kalmış olabilir.")
    manifest = json.loads((source / MANIFEST).read_text(encoding="utf-8"))
    for name in (*(f"{database}.dump" for database in DATABASES), FILES):
        path = source / name
        if not path.is_file() or _sha256(path) != manifest["sha256"].get(name):
            raise SystemExit(f"{path.name} eksik ya da bozuk, hiçbir şey yüklemedim.")
    _say(f"Yedeğin tarihi {manifest['created_at']}, sürümü {manifest['release']}")


def _say(text: str) -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def _command(*command: str) -> str:
    result = subprocess.run(  # noqa: S603 (komutlar bu dosyadan gelir)
        command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace", check=False
    )
    if result.returncode:
        raise SystemExit(f"{' '.join(command)} başarısız oldu: {result.stderr.strip()[-500:]}")
    return result.stdout.strip()


def _compose(*args: str) -> str:
    return _command("docker", "compose", *args)


def start_stores() -> None:
    """Veritabanını ve bu makinedeyse dosya deposunu açar. Canlıdaki depo compose'da olmayabilir."""
    present = set(_compose("config", "--services").split())
    _compose("up", "-d", "--wait", *sorted(STORES & present))


def require_only_stores() -> None:
    """Açık bir servis, yükleme sürerken veritabanına yazabilir."""
    running = _compose("ps", "--services", "--status", "running").split()
    others = sorted(set(running) - STORES)
    if others:
        raise SystemExit(f"Önce şunları durdur: {', '.join(others)}")


def _migrate(service: str) -> None:
    _compose("run", "--rm", "--no-deps", f"{service}-migrate")


def _release() -> str:
    """Çalışan sürüm. Sunucuda .env'deki IMAGE_TAG, yerelde git'teki commit."""
    environment = _compose("config", "--environment").splitlines()
    values = dict(line.split("=", 1) for line in environment if "=" in line)
    return values.get("IMAGE_TAG") or _command("git", "rev-parse", "HEAD")


def main() -> None:
    os.umask(0o077)
    parser = argparse.ArgumentParser(
        description="Veritabanlarını ve dosyaları yedekler, geri yükler."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    save = commands.add_parser("backup", help="sekiz veritabanının ve dosyaların yedeğini alır")
    save.add_argument("--folder", type=Path, default=DEFAULT_FOLDER)
    load = commands.add_parser("restore", help="yedeği boş bir ortama yükler")
    load.add_argument("source", type=Path)
    args = parser.parse_args()

    postgres = Postgres(["docker", "compose", "exec", "-T", "postgres"])
    files = Container(["docker", "compose", "run", "--rm", "--no-deps", "-T", "media-jobs"])
    if args.command == "backup":
        _say(f"Yedek hazır: {backup(postgres, files, args.folder, _release())}")
        return
    require_only_stores()
    start_stores()
    restore(postgres, files, args.source, _migrate)
    _say("Yedek yüklendi. Şimdi servisleri aç: docker compose up -d")


if __name__ == "__main__":
    main()
