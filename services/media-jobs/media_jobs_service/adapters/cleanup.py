"""media-jobs'un saatlik temizliği. Saklama süreleri docs/DATA_RETENTION.md'de."""

from datetime import timedelta

from codit_platform.cleanup import DeleteBatch, delete_old_rows, sent_events
from codit_platform.cleanup import processed_events as old_processed_events
from codit_platform.deleted_accounts import LATE_DATA_EXPECTED_FOR, old_deleted_accounts
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.tables import (
    deleted_accounts,
    deleted_conversations,
    job_cancellations,
    outbox,
    processed_events,
)

# İptal izi, iptalden sonra gelen createJob'u reddetmek içindir. chat aynı mesaj için
# createJob'u en fazla birkaç dakika tekrarlar.
JOB_CANCELLATIONS_KEPT_FOR = timedelta(days=1)


def cleanup_steps(engine: AsyncEngine) -> dict[str, DeleteBatch]:
    return {
        "job_cancellations": delete_old_rows(
            engine,
            job_cancellations,
            job_cancellations.c.created_at,
            JOB_CANCELLATIONS_KEPT_FOR,
        ),
        "sent_events": sent_events(engine, outbox),
        "tbl_processed_events": old_processed_events(engine, processed_events),
        "tbl_deleted_accounts": old_deleted_accounts(engine, deleted_accounts),
        # Sohbetin verisi bu süreden sonra gelmez. Silme kaydı ayrıca tutulmaz.
        "tbl_deleted_conversations": delete_old_rows(
            engine,
            deleted_conversations,
            deleted_conversations.c.deleted_at,
            LATE_DATA_EXPECTED_FOR,
        ),
    }
