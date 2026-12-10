"""Alembic migration'larını çalıştırır.

Her servisin migrations/env.py dosyası yalnızca bu fonksiyonu çağırır.
Migration uygulama açılırken değil, ayrı bir komutla çalışır:
uv run alembic -c services/<ad>/pyproject.toml upgrade head
"""

from alembic import context
from sqlalchemy import MetaData, create_engine
from sqlalchemy.pool import NullPool

from codit_platform.db import CONNECT_TIMEOUT_SECONDS


def run_migrations(target_metadata: MetaData, url: str) -> None:
    """Veritabanında henüz uygulanmamış migration'ları sırayla uygular.

    Alembic hangi migration'ın uygulandığını veritabanındaki alembic_version
    tablosuna yazar. Komut tekrar çalışınca yalnızca yenileri uygular.
    """
    # Uygulamadaki async engine'in aksine burada normal (sync) bağlanılır.
    # psycopg ikisini de desteklediği için adres aynıdır.
    # NullPool: komut tek seferlik, bağlantıyı saklamaya gerek yok.
    engine = create_engine(
        url,
        poolclass=NullPool,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                # Her migration kendi transaction'ında çalışır. Biri hata verirse
                # öncekiler kalır, komut düzeltilip tekrar çalıştırılınca kaldığı yerden devam eder.
                transaction_per_migration=True,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()
