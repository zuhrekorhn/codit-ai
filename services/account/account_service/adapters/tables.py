"""account veritabanının tabloları (SQLAlchemy).

Tablolar services/account/SCHEMA.md dosyasına göre buraya eklenir.
Alembic yeni bir migration yazarken bu tanımlarla veritabanını karşılaştırır.
"""

from codit_platform.db import NAMING_CONVENTION
from sqlalchemy import MetaData

metadata = MetaData(naming_convention=NAMING_CONVENTION)
