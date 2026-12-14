"""Silinmiş hesapların listesi (tbl_deleted_accounts).

user.deleted olayını dinleyen her servis, silinen çalışma alanını kendi veritabanındaki bu
tabloya yazar. Silmeden sonra gelen veriyi temizlik görevi bu listeye bakarak bulur. Silme
kuralının kendisi her serviste farklıdır, o yüzden burada değildir (docs/DATA_RETENTION.md).
"""

from datetime import timedelta

from sqlalchemy import UUID, Column, ColumnElement, DateTime, MetaData, Table, func
from sqlalchemy.ext.asyncio import AsyncEngine

from codit_platform.cleanup import DeleteBatch, delete_old_rows

# Satır, servisin silmeyi yaptığının kaydıdır ve en az 3 yıl kalır. 1096: içinde artık yıl
# olan 3 yıl. Süre danışman teyidi bekliyor.
DELETED_ACCOUNTS_KEPT_FOR = timedelta(days=1096)
# Ölü mektup kuyruğundan elle geri konan bir olay en fazla bu kadar geç gelir.
LATE_DATA_EXPECTED_FOR = timedelta(days=90)


def deleted_accounts_table(metadata: MetaData) -> Table:
    """tbl_deleted_accounts tablosunu servisin kendi metadata'sına ekler."""
    return Table(
        "tbl_deleted_accounts",
        metadata,
        Column("workspace_id", UUID(as_uuid=True), primary_key=True),
        Column("user_id", UUID(as_uuid=True), nullable=False),
        # Olayın bu serviste işlendiği zaman.
        Column("deleted_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    )


def may_get_late_data(table: Table) -> ColumnElement[bool]:
    """Temizlik görevinin bakacağı hesaplar: verisi hâlâ gelebilecek kadar yeni silinenler."""
    return table.c.deleted_at > func.now() - LATE_DATA_EXPECTED_FOR


def old_deleted_accounts(engine: AsyncEngine, table: Table) -> DeleteBatch:
    """Saklama süresi dolan satırları silen temizlik adımı."""
    return delete_old_rows(engine, table, table.c.deleted_at, DELETED_ACCOUNTS_KEPT_FOR)
