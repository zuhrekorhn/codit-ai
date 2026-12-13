"""Bütün testlerin ortak fixture'ları.

Veritabanı testleri Docker'daki PostgreSQL'e bağlanır (docker compose up -d).
Her test kendine ait boş bir veritabanı alır, test bitince bu veritabanı silinir.
RabbitMQ ve Redis testleri de aynı şekilde Docker'dakilere bağlanır.
Yerelde PostgreSQL, RabbitMQ ya da Redis kapalıysa bu testler atlanır. CI'da atlanmaz, hata verir.
"""

import os
import secrets
import socket
from collections.abc import Iterator
from typing import NoReturn
from urllib.parse import quote

import pytest
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import OperationalError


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
