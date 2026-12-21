"""media-jobs'un saatlik temizliği. Saklama süreleri docs/DATA_RETENTION.md'de."""

from datetime import timedelta

from codit_platform.cleanup import DeleteBatch, delete_old_rows, sent_events
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.tables import job_cancellations, outbox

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
    }
