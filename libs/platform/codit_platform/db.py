"""Veritabanı bağlantısı.

Servisler PostgreSQL'e psycopg 3 sürücüsüyle bağlanır. Adres şu biçimdedir:
postgresql+psycopg://kullanici:parola@sunucu:5432/veritabani

Aynı adres hem uygulamada (async) hem Alembic'te (normal) çalışır, çünkü
psycopg ikisini de destekler.
"""

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

DRIVER = "postgresql+psycopg"

# Veritabanına bağlanmak için en fazla bu kadar saniye beklenir.
# Veritabanı cevap vermezse istek sonsuza kadar asılı kalmaz.
CONNECT_TIMEOUT_SECONDS = 5

# Kısıtlara (primary key, unique, foreign key...) elle ad vermesek de
# PostgreSQL'de hep aynı kurala göre ad alırlar. Ad belli olunca Alembic bir
# kısıtı sonradan bulup değiştirebilir ya da silebilir.
# Örnek: tbl_conversations tablosundaki slug sütununun UNIQUE kısıtı
# uq_tbl_conversations_slug adını alır.
NAMING_CONVENTION: dict[str, str] = {
    "pk": "pk_%(table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
}


def create_engine(url: str) -> AsyncEngine:
    """Verilen adrese bağlanan async bağlantı havuzunu (engine) kurar.

    Engine servis açılırken bir kez kurulur. Kurulurken veritabanına
    bağlanmaz, ilk sorguda bağlanır.
    """
    driver = make_url(url).drivername
    if driver != DRIVER:
        raise ValueError(f"Veritabanı adresi {DRIVER}:// ile başlamalı, gelen sürücü: {driver}")
    return create_async_engine(
        url,
        # Havuzdaki bir bağlantıyı vermeden önce hâlâ açık mı diye kontrol eder.
        # Veritabanı yeniden başlarsa ilk istek kopuk bağlantıya düşmez.
        pool_pre_ping=True,
        # Sorgunun değerleri kişisel veri olabilir. Hata metnine, oradan da log'a girmesin.
        hide_parameters=True,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )
