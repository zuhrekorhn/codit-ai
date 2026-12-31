"""Bütün testlerin ortak fixture'ları.

Veritabanı testleri Docker'daki PostgreSQL'e bağlanır (docker compose up -d).
Her test kendine ait boş bir veritabanı alır, test bitince bu veritabanı silinir.
RabbitMQ, Redis ve dosya deposu testleri de aynı şekilde Docker'dakilere bağlanır.
Yerelde bunlardan biri kapalıysa onun testleri atlanır. CI'da atlanmaz, hata verir.
"""

import functools
import gc
import os
import secrets
import socket
import subprocess
import sys
import typing
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal, NoReturn
from urllib.parse import quote, urlsplit

import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, create_engine, make_url, text
from sqlalchemy.exc import OperationalError

if TYPE_CHECKING:
    from types_boto3_s3 import S3Client


class _AdminSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    postgres_password: SecretStr | None = None
    rabbitmq_password: SecretStr | None = None
    redis_password: SecretStr | None = None


def _admin_url(database: str) -> URL:
    password = _AdminSettings().postgres_password
    if password is None:
        _skip_or_fail("POSTGRES_PASSWORD yok")
    return URL.create(
        "postgresql+psycopg",
        username="postgres",
        password=password.get_secret_value(),
        host="127.0.0.1",
        port=5432,
        database=database,
    )


def _skip_or_fail(reason: str) -> NoReturn:
    if os.environ.get("CI"):
        pytest.fail(f"{reason}, CI'da veritabanı testleri atlanamaz")
    pytest.skip(f"{reason}, veritabanı testleri atlandı (docker compose up -d)")


@pytest.fixture
def empty_database_url() -> Iterator[str]:
    """Bu test için açılan boş bir veritabanının adresi."""
    name = f"test_{secrets.token_hex(4)}"
    admin = create_engine(
        _admin_url("postgres"),
        isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": 5},
    )
    try:
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{name}"'))
    except OperationalError:
        admin.dispose()
        _skip_or_fail("PostgreSQL'e bağlanılamadı")

    try:
        yield _admin_url(name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def app_role(empty_database_url: str) -> str:
    """Servislerin az yetkili kullanıcısının testlerdeki karşılığı (ör. chat_app).

    Roller veritabanına değil bütün sunucuya aittir. Bu yüzden testler gerçek adları kullanmaz ve
    rolü silmez, aynı anda koşan başka bir test onu kullanıyor olabilir. Rolle giriş yapılamaz.
    """
    engine = create_engine(empty_database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "DO $$ BEGIN CREATE ROLE test_app NOLOGIN;"
                " EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$"
            )
        )
    engine.dispose()
    return "test_app"


@pytest.fixture
def migrate_for_app(
    empty_database_url: str, app_role: str, monkeypatch: pytest.MonkeyPatch
) -> Callable[[str], str]:
    """Servisin gerçek migration'larını uygular, az yetkili kullanıcıyla bağlanan adresi döner."""

    def migrate(service: str) -> str:
        prefix = service.upper().replace("-", "_")
        monkeypatch.setenv(f"{prefix}_DATABASE_URL", empty_database_url)
        pyproject = Path(__file__).parent / "services" / service / "pyproject.toml"
        command.upgrade(Config(toml_file=pyproject, attributes={"app_role": app_role}), "head")
        # Bağlantı açılırken role geçilir, sonraki her sorgu onun yetkisiyle çalışır.
        url = make_url(empty_database_url).update_query_dict({"options": f"-c role={app_role}"})
        return url.render_as_string(hide_password=False)

    return migrate


@pytest.fixture
def rabbitmq_url() -> str:
    """Docker'daki RabbitMQ'nun adresi (docker compose up -d).

    Testler gerçek codit.events exchange'ine dokunmaz, kendi geçici exchange'lerini açar.
    Yerelde RabbitMQ kapalıysa bu testler atlanır. CI'da atlanmaz, hata verir.
    """
    password = _AdminSettings().rabbitmq_password
    if password is None:
        _skip_or_fail("RABBITMQ_PASSWORD yok")
    try:
        socket.create_connection(("127.0.0.1", 5672), timeout=2).close()
    except OSError:
        _skip_or_fail("RabbitMQ'ya bağlanılamadı")
    return f"amqp://codit:{quote(password.get_secret_value(), safe='')}@127.0.0.1:5672/"


@pytest.fixture
def test_sender(monkeypatch: pytest.MonkeyPatch) -> str:
    """Testlerin kuyruğa olay bırakan kullanıcısı. Mesajın user_id alanına bu ad yazılır.

    Tüketici olayı yalnızca onu yayınlayan servisin kullanıcısından kabul eder. Testlerin
    RabbitMQ'sunda tek kullanıcı var, bu yüzden her türün yayınlayanı o sayılır.
    """
    from codit_platform.consumer import EVENT_PRODUCERS

    for event_type in EVENT_PRODUCERS:
        monkeypatch.setitem(EVENT_PRODUCERS, event_type, "codit")
    return "codit"


@pytest.fixture
def redis_url() -> str:
    """Docker'daki Redis'in adresi. Servislerin kullandığı 0 yerine 15 numaralı veritabanı.

    Yerelde Redis kapalıysa bu testler atlanır. CI'da atlanmaz, hata verir. CI'daki Redis'in
    parolası yoktur, orada REDIS_PASSWORD boş verilir.
    """
    password = _AdminSettings().redis_password
    if password is None:
        _skip_or_fail("REDIS_PASSWORD yok")
    try:
        socket.create_connection(("127.0.0.1", 6379), timeout=2).close()
    except OSError:
        _skip_or_fail("Redis'e bağlanılamadı")
    secret = password.get_secret_value()
    auth = f":{quote(secret, safe='')}@" if secret else ""
    return f"redis://{auth}127.0.0.1:6379/15"


@pytest.fixture(autouse=True)
def _clear_app_caches() -> Iterator[None]:
    """Test bitince FastAPI'nin ve typing'in lru_cache'lerini boşaltır.

    FastAPI bir bağımlılığın async mı, generator mı olduğunu fonksiyonun kendisini anahtar yapan
    lru_cache'lerde saklar (her biri 4096 kayıt). Bizim bağımlılıklarımız create_app içinde
    kurulan closure'lar, her biri o uygulamanın bütün nesnelerini (engine, istemciler, boto3)
    tutar. Canlıda uygulama bir kez kurulur, sorun yok. Testlerde her test yeni bir uygulama
    kurar ve önbellek binlerce eski uygulamayı bellekte tutar. Bu temizlik yokken izlenen nesne
    sayısı takımın ortasında 4,2 milyona çıkıyor, tam çöp toplama turu 2 saniye sürüyordu.
    Temizlikle tepe 0,8 milyon, en uzun tur 0,4 saniye.

    typing de Annotated[..., Depends(bağımlılık)] ifadelerini kendi lru_cache'lerinde saklar
    (her biri 128 kayıt). O önbellek de closure'ı ve onunla birlikte uygulamayı tutar.

    FastAPI'nin önbellekleri adlarıyla değil türleriyle bulunur. FastAPI onları yeniden
    adlandırsa da temizlik sürer. Önbellekler başka bir yere taşınırsa
    tests/fixtures/test_app_caches.py düşer.
    """
    yield
    for clear in getattr(typing, "_cleanups", ()):
        clear()
    for name, module in list(sys.modules.items()):
        if name != "fastapi" and not name.startswith("fastapi."):
            continue
        for value in list(vars(module).values()):
            if isinstance(value, functools._lru_cache_wrapper):
                value.cache_clear()


@pytest.fixture
def no_gc_pause() -> Iterator[None]:
    """Test sürerken Python'un çöp toplayıcısı çalışmaz.

    Bütün testler tek süreçte koşar. FastAPI önbellekleri eski uygulamaları tutarken
    (_clear_app_caches) tam bir çöp toplama turu CI'da 2,5 saniye sürdü ve o sürede olay
    döngüsü durdu. Kısa süre sınırıyla aynı anda çok istek gönderen testler bu duraklamada
    düşüyordu. Tur artık kısa, ama bu testler yüz milisaniyelik bir duraklamaya da duyarlı.
    Fixture testin ölçtüğü şeyi değiştirmez, yalnızca test sürecinin kendi duraklamasını kaldırır.
    """
    enabled = gc.isenabled()
    gc.disable()
    yield
    if enabled:
        gc.enable()


class StorageSettings(BaseSettings):
    """Dosya deposunun adresi ve anahtarları (ADR 0016).

    Değerler ortamdan gelir. Böylece aynı testler canlı için aday bir depoya karşı da koşar.
    """

    model_config = SettingsConfigDict(
        env_prefix="MEDIA_JOBS_STORAGE_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    endpoint: str = "http://127.0.0.1:8333"
    bucket: str = "media-files"
    region: str = "us-east-1"
    addressing_style: Literal["path", "virtual"] = "path"
    access_key: SecretStr | None = None
    secret_key: SecretStr | None = None


@dataclass(frozen=True)
class Storage:
    """Bir testin depoda kullandığı yer: kendi rastgele öneki altında."""

    settings: StorageSettings
    client: "S3Client"
    prefix: str

    @property
    def bucket(self) -> str:
        return self.settings.bucket

    def key(self, name: str) -> str:
        return f"{self.prefix}{name}"

    def client_with(self, access_key: str | None, secret_key: str | None) -> "S3Client":
        """Başka anahtarlarla bir istemci. İkisi de None ise imzasız (anonim) istek gönderir."""
        return storage_client(self.settings, access_key, secret_key)


def storage_client(
    settings: StorageSettings, access_key: str | None, secret_key: str | None
) -> "S3Client":
    """ADR 0016'daki ayarlarla bir S3 istemcisi."""
    import boto3
    from botocore import UNSIGNED
    from botocore.config import Config

    config = Config(
        region_name=settings.region,
        signature_version=UNSIGNED if access_key is None else "s3v4",
        s3={"addressing_style": settings.addressing_style},
        request_checksum_calculation="when_required",
        response_checksum_validation="when_required",
        retries={"mode": "standard", "max_attempts": 3},
        connect_timeout=2,
        read_timeout=10,
    )
    return boto3.session.Session().client(
        "s3",
        endpoint_url=settings.endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        config=config,
    )


@pytest.fixture
def storage() -> Iterator[Storage]:
    """Docker'daki dosya deposu (docker compose up -d storage).

    Her test rastgele bir test-<hex>/ öneki alır ve test bitince o önekteki her şey silinir.
    Yerelde depo kapalıysa bu testler atlanır. CI'da atlanmaz, hata verir.
    """
    settings = StorageSettings()
    if settings.access_key is None or settings.secret_key is None:
        _skip_or_fail("MEDIA_JOBS_STORAGE_ACCESS_KEY ya da MEDIA_JOBS_STORAGE_SECRET_KEY yok")
    address = urlsplit(settings.endpoint)
    port = address.port or (443 if address.scheme == "https" else 80)
    try:
        socket.create_connection((address.hostname or "", port), timeout=2).close()
    except OSError:
        _skip_or_fail("Dosya deposuna bağlanılamadı")
    client = storage_client(
        settings, settings.access_key.get_secret_value(), settings.secret_key.get_secret_value()
    )
    place = Storage(settings=settings, client=client, prefix=f"test-{secrets.token_hex(6)}/")
    try:
        yield place
    finally:
        pages = client.get_paginator("list_objects_v2").paginate(
            Bucket=place.bucket, Prefix=place.prefix
        )
        for page in pages:
            for item in page.get("Contents", []):
                client.delete_object(Bucket=place.bucket, Key=item["Key"])


@pytest.fixture
def storage_container() -> str:
    """Yerel dosya deposunun konteyneri. SeaweedFS'e özel testler içine komut gönderir.

    Konteyner compose'un etiketleriyle bulunur. Böylece compose dosyasının yeniden okunması ve
    .env gerekmez.
    """
    try:
        found = subprocess.run(
            [  # noqa: S607 (docker PATH'ten bulunur)
                "docker",
                "ps",
                "-q",
                "--filter",
                "label=com.docker.compose.project=codit-ai",
                "--filter",
                "label=com.docker.compose.service=storage",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        _skip_or_fail("docker çalışmıyor")
    container = found.stdout.strip()
    if not container:
        _skip_or_fail("Dosya deposunun konteyneri yok")
    return container
