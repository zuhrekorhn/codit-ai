"""chat testlerinin ortak fixture'ları."""

import asyncio
import base64
from collections.abc import AsyncIterator
from typing import Any

import pytest
from codit_platform.db import create_engine
from pydantic import SecretStr
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.env_master_key import EnvMasterKey
from chat_service.adapters.tables import guest_settings, metadata
from chat_service.config import ChatApiSettings

MASTER_KEYS = "mk1=" + base64.b64encode(b"a" * 32).decode()


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    """Tabloları açılmış, bu teste ait gerçek bir veritabanı."""
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
        # Migration'ın yazdığı başlangıç ayarı.
        await connection.execute(insert(guest_settings).values(max_characters=4_000))
    yield engine
    await engine.dispose()


@pytest.fixture
async def cipher(engine: AsyncEngine) -> DataKeyCipher:
    cipher = DataKeyCipher(engine, EnvMasterKey(SecretStr(MASTER_KEYS)))
    await cipher.load()
    return cipher


@pytest.fixture
def settings(
    empty_database_url: str, redis_url: str, monkeypatch: pytest.MonkeyPatch
) -> ChatApiSettings:
    """Bu testin veritabanına ve Redis'e bağlanan ayarlar. .env okunmaz, diğer adresler sahte."""
    monkeypatch.setenv("CHAT_DATABASE_URL", empty_database_url)
    monkeypatch.setenv("CHAT_MASTER_KEYS", MASTER_KEYS)
    monkeypatch.setenv("KEYCLOAK_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("KEYCLOAK_ISSUER", "http://127.0.0.1:1/realms/codit")
    monkeypatch.setenv("KEYCLOAK_CHAT_CLIENT_SECRET", "yok")
    monkeypatch.setenv("CHAT_REDIS_URL", redis_url)
    monkeypatch.setenv("MODEL_URL", "http://model")
    monkeypatch.setenv("ACCOUNT_URL", "http://account")
    monkeypatch.setenv("BILLING_URL", "http://billing")
    monkeypatch.setenv("MEDIA_JOBS_URL", "http://media-jobs")
    monkeypatch.setenv("REQUIRED_CONSENTS", "terms:v2, privacy_notice:v1")
    return ChatApiSettings(_env_file=None)
