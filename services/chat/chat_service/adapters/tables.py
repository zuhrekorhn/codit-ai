"""chat veritabanının tabloları (SQLAlchemy).

Tablolar services/chat/SCHEMA.md dosyasına göre buraya eklenir.
Alembic yeni bir migration yazarken bu tanımlarla veritabanını karşılaştırır.
"""

from codit_platform.db import NAMING_CONVENTION
from codit_platform.outbox import outbox_table
from sqlalchemy import MetaData

metadata = MetaData(naming_convention=NAMING_CONVENTION)

# Giden olaylar (message.completed, message.failed). Tanımı libs/platform'da,
# bütün servislerde aynı. Olayı iş verisiyle aynı transaction'da write_event yazar.
outbox = outbox_table(metadata)
