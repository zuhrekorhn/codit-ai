"""chat testlerinin ortak fixture'ları."""

import asyncio
import base64
from collections.abc import AsyncIterator
from typing import Any

import pytest
from codit_platform.db import create_engine
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.env_master_key import EnvMasterKey
from chat_service.adapters.tables import metadata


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
    yield engine
    await engine.dispose()


@pytest.fixture
async def cipher(engine: AsyncEngine) -> DataKeyCipher:
    setting = SecretStr("mk1=" + base64.b64encode(b"a" * 32).decode())
    cipher = DataKeyCipher(engine, EnvMasterKey(setting))
    await cipher.load()
    return cipher
