"""Yedekleme betiğini iki geçici PostgreSQL ile dener: birinden alır, boş olana yükler.

Konteynerler compose'daki imaj ve betiklerle açılır, test bitince silinir.
"""

import json
import os
import secrets
import subprocess
import sys
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import db_backup  # noqa: E402

POSTGRES = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))["services"][
    "postgres"
]
INIT = ROOT / "infra" / "postgres" / "init"
# media-jobs konteynerinin yerine geçer: yedekte bir bayt dizisi yazar, yüklemede onu ister.
FAKE_FILES = """
import sys
if sys.argv[-1] == "save":
    sys.stdout.buffer.write(b"dosyalar")
elif sys.stdin.buffer.read() != b"dosyalar":
    raise SystemExit("dosyalar gelmedi")
"""
FILES = db_backup.Container([sys.executable, "-c", FAKE_FILES])
# Gerçek tablonun betiği ilgilendiren sütunları.
TABLES = """
CREATE TABLE tbl_outbox (id int PRIMARY KEY, published_at timestamptz,
    attempts int NOT NULL DEFAULT 0, next_attempt_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE tbl_audit_logs (id int PRIMARY KEY, note text);
GRANT SELECT, INSERT ON tbl_audit_logs TO chat_app;
INSERT INTO tbl_audit_logs VALUES (1, 'Zühre''nin kaydı');
INSERT INTO tbl_outbox VALUES
    (1, now() - interval '1 day', 3, now() - interval '1 day'),
    (2, now() - interval '85 days', 0, now() - interval '85 days'),
    (3, NULL, 2, now() + interval '1 hour');
"""


def _docker(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 (argümanlar bu dosyadan gelir)
        ["docker", *args],  # noqa: S607 (docker PATH'ten bulunur)
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        check=check,
    )


def _start(name: str) -> db_backup.Postgres:
    variables = [f"--env={key}={key}" for key in POSTGRES["environment"]]
    _docker(
        "run", "--detach", "--name", name, *variables,
        "--volume", f"{INIT}:/docker-entrypoint-initdb.d:ro", POSTGRES["image"],
    )  # fmt: skip
    deadline = time.monotonic() + 45
    while _docker("exec", name, "pg_isready", "-h", "127.0.0.1", check=False).returncode:
        assert time.monotonic() < deadline, _docker("logs", name).stderr[-2000:]
        time.sleep(0.3)
    return db_backup.Postgres(["docker", "exec", "--interactive", name])


@pytest.fixture(scope="module")
def servers() -> Iterator[tuple[db_backup.Postgres, db_backup.Postgres]]:
    """Dolu sunucu ve boş sunucu."""
    try:
        _docker("version")
    except (OSError, subprocess.SubprocessError):
        if os.environ.get("CI"):
            raise
        pytest.skip("docker çalışmıyor")
    names = [f"test-db-backup-{secrets.token_hex(4)}" for _ in range(2)]
    try:
        with ThreadPoolExecutor() as pool:
            source, target = pool.map(_start, names)
        source.sql("chat", "SET ROLE chat;" + TABLES)
        source.sql("keycloak", "CREATE TABLE realm (id int); INSERT INTO realm VALUES (7)")
        yield source, target
    finally:
        _docker("rm", "--force", "--volumes", *names, check=False)


@pytest.fixture(scope="module")
def saved(
    servers: tuple[db_backup.Postgres, db_backup.Postgres],
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:
    return db_backup.backup(servers[0], FILES, tmp_path_factory.mktemp("yedek"), release="surum-1")


def test_yedek_butun_veritabanlarini_ve_surumu_icerir(saved: Path) -> None:
    script = (INIT / "01-service-databases.sh").read_text(encoding="utf-8")
    created = {line.split()[1] for line in script.splitlines() if "_PASSWORD" in line}
    manifest = json.loads((saved / "manifest.json").read_text(encoding="utf-8"))

    assert set(db_backup.DATABASES) == created
    assert {path.stem for path in saved.glob("*.dump")} == created
    assert set(manifest["sha256"]) == {path.name for path in saved.iterdir()} - {"manifest.json"}
    assert (saved / "files.tar").read_bytes() == b"dosyalar"
    assert manifest["release"] == "surum-1"
    assert manifest["postgres"].startswith("18.")


def test_geri_yukleme_sirasi_ve_sonucu(
    servers: tuple[db_backup.Postgres, db_backup.Postgres], saved: Path
) -> None:
    source, target = servers
    steps: list[str] = []

    def migrate(service: str) -> None:
        # Migration çalışırken yedek yüklenmiş, olaylar henüz geri alınmamış olmalı.
        if service == "chat":
            count = "SELECT count(*) FROM tbl_outbox WHERE published_at IS NULL"
            assert target.sql("chat", count) == "1"
        steps.append(service)

    db_backup.restore(target, FILES, saved, migrate)

    assert steps == ["account", "billing", "chat", "media-jobs", "model", "usage"]
    assert target.sql("keycloak", "SELECT id FROM realm") == "7"
    for query in (
        "SELECT note FROM tbl_audit_logs",
        "SELECT tableowner FROM pg_tables WHERE tablename = 'tbl_audit_logs'",
        "SELECT relacl FROM pg_class WHERE relname = 'tbl_audit_logs'",
    ):
        assert target.sql("chat", query) == source.sql("chat", query) != ""
    # Bir günlük olay yeniden gider. 85 günlük olay gitmez, dinleyen servis onu tanımayabilir.
    # Hiç gitmemiş olayın bekleme süresi değişmez.
    waiting = (
        "SELECT id, attempts, next_attempt_at <= now() FROM tbl_outbox"
        " WHERE published_at IS NULL ORDER BY id"
    )
    assert target.sql("chat", waiting).split() == ["1|0|t", "3|2|f"]
    # Yedek alınan sunucuda hiçbir şey değişmez.
    assert source.sql("chat", waiting).split() == ["3|2|f"]

    # Dolu veritabanının üstüne yazılmaz.
    with pytest.raises(SystemExit, match="boş değil"):
        db_backup.restore(target, FILES, saved, migrate)


def test_bozuk_yedek_hicbir_sey_yuklemeden_reddedilir(
    servers: tuple[db_backup.Postgres, db_backup.Postgres], saved: Path, tmp_path: Path
) -> None:
    for path in saved.iterdir():
        (tmp_path / path.name).write_bytes(path.read_bytes())
    (tmp_path / "usage.dump").write_bytes(b"yarim")

    with pytest.raises(SystemExit, match=r"usage\.dump"):
        db_backup.restore(servers[0], FILES, tmp_path, lambda _: None)


def test_yarida_kalan_yedek_tamam_gorunmez(tmp_path: Path) -> None:
    broken = db_backup.Postgres([sys.executable, "-c", "raise SystemExit(3)"])

    with pytest.raises(SystemExit):
        db_backup.backup(broken, FILES, tmp_path, release="x")

    assert not list(tmp_path.glob("*/manifest.json"))


def test_dosyalar_alinamazsa_yedek_tamam_sayilmaz(
    servers: tuple[db_backup.Postgres, db_backup.Postgres], tmp_path: Path
) -> None:
    broken = db_backup.Container([sys.executable, "-c", "raise SystemExit(3)"])

    with pytest.raises(SystemExit):
        db_backup.backup(servers[0], broken, tmp_path, release="x")

    assert not list(tmp_path.glob("*/manifest.json"))


def test_olaylari_dinleyenin_yedegi_gonderenden_once_alinir() -> None:
    """Ters sırada, iki yedek arasında gönderilen olay ikisinde de bulunmazdı."""
    order = db_backup.DATABASES

    assert set(order[:2]) == {"usage", "billing"}
    assert order.index("chat") < order.index("account") < order.index("keycloak")


@pytest.mark.parametrize(
    ("running", "allowed"), [(["postgres", "storage"], True), (["postgres", "chat-worker"], False)]
)
def test_servisler_calisirken_geri_yuklenmez(
    monkeypatch: pytest.MonkeyPatch, running: list[str], allowed: bool
) -> None:
    monkeypatch.setattr(db_backup, "_compose", lambda *_: "\n".join(running))

    if allowed:
        db_backup.require_only_stores()
    else:
        with pytest.raises(SystemExit, match="chat-worker"):
            db_backup.require_only_stores()


def test_yeniden_gonderme_siniri_kimliklerin_saklama_suresinden_kisa() -> None:
    from codit_platform.cleanup import PROCESSED_EVENTS_KEPT_FOR, SENT_EVENTS_KEPT_FOR

    assert SENT_EVENTS_KEPT_FOR.days < db_backup.REPLAY_DAYS < PROCESSED_EVENTS_KEPT_FOR.days
