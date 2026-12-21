import asyncio

import pytest
from codit_platform.db import NAMING_CONVENTION, create_engine
from sqlalchemy import Column, ForeignKey, Integer, MetaData, String, Table, UniqueConstraint, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.pool import QueuePool
from sqlalchemy.schema import CreateTable

URL = "postgresql+psycopg://chat:parola@127.0.0.1:5432/chat"


def test_psycopg_adresi_async_baglanti_havuzu_acar() -> None:
    engine = create_engine(URL)

    assert engine.dialect.driver == "psycopg"
    assert engine.dialect.is_async


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://chat:parola@127.0.0.1:5432/chat",
        "postgresql+asyncpg://chat:parola@127.0.0.1:5432/chat",
        "sqlite+aiosqlite:///chat.db",
    ],
)
def test_baska_surucu_verilirse_hata_verir(url: str) -> None:
    with pytest.raises(ValueError, match="postgresql\\+psycopg"):
        create_engine(url)


def test_havuz_en_fazla_istenen_kadar_baglanti_acar(empty_database_url: str) -> None:
    async def open_three() -> None:
        engine = create_engine(empty_database_url, max_connections=2)
        try:
            async with engine.connect(), engine.connect(), asyncio.timeout(0.5), engine.connect():
                pass
        finally:
            await engine.dispose()

    with pytest.raises(TimeoutError):
        asyncio.run(open_three(), loop_factory=asyncio.SelectorEventLoop)


def test_havuz_dolunca_istenen_sure_kadar_bekler(empty_database_url: str) -> None:
    async def wait_for_second() -> float:
        engine = create_engine(empty_database_url, max_connections=1, pool_timeout=0.2)
        loop = asyncio.get_running_loop()
        try:
            async with engine.connect():
                started = loop.time()
                with pytest.raises(SQLAlchemyTimeoutError):
                    async with engine.connect():
                        pass
                return loop.time() - started
        finally:
            await engine.dispose()

    waited = asyncio.run(wait_for_second(), loop_factory=asyncio.SelectorEventLoop)

    assert 0.15 < waited < 2


def test_havuzun_bekleme_suresi_varsayilan_olarak_degismedi() -> None:
    pool = create_engine(URL).pool

    assert isinstance(pool, QueuePool)
    assert pool.timeout() == 30


def test_hata_metni_sorgunun_degerlerini_tasimaz(empty_database_url: str) -> None:
    # Yakalanmayan hata log'a metniyle yazılır. Sorgunun değerleri kişisel veri olabilir.
    async def query() -> None:
        engine = create_engine(empty_database_url)
        try:
            async with engine.connect() as connection:
                await connection.execute(
                    text("SELECT 1 FROM tbl_yok WHERE email = :email"), {"email": "ayse@ornek.com"}
                )
        finally:
            await engine.dispose()

    with pytest.raises(ProgrammingError) as error:
        asyncio.run(query(), loop_factory=asyncio.SelectorEventLoop)

    assert "tbl_yok" in str(error.value)
    assert "ayse@ornek.com" not in str(error.value)


def test_kisitlar_adlandirma_kuralina_gore_ad_alir() -> None:
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    Table("tbl_users", metadata, Column("id", Integer, primary_key=True))
    conversations = Table(
        "tbl_conversations",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("user_id", Integer, ForeignKey("tbl_users.id")),
        Column("slug", String),
        UniqueConstraint("slug"),
    )

    ddl = str(CreateTable(conversations).compile(dialect=create_engine(URL).dialect))

    assert "CONSTRAINT pk_tbl_conversations PRIMARY KEY" in ddl
    assert "CONSTRAINT uq_tbl_conversations_slug UNIQUE" in ddl
    assert "CONSTRAINT fk_tbl_conversations_user_id_tbl_users FOREIGN KEY" in ddl
