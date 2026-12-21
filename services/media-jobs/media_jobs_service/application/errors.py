"""application'ın verdiği, API'nin sözleşmedeki kodlara çevirdiği hatalar."""


class JobConflictError(Exception):
    """Aynı message_id başka bir gövdeyle geldi (409 job_conflict)."""


class JobCancelledError(Exception):
    """message_id için iptal izi var (409 job_cancelled)."""


class JobNotFoundError(Exception):
    """İş hiç açılmadı ya da iptal izi var (404)."""


class JobStartedError(Exception):
    """İş başladı, görsel durdurulamaz (409 job_started)."""


class JobClosedError(Exception):
    """İş bitti ya da hiç başlamadan kapandı (409 job_closed). chat olayı bekler."""


class MediaFileNotFoundError(Exception):
    """Dosya yok, başka çalışma alanının, silinmiş ya da okunamıyor (404). Adı yerleşik
    FileNotFoundError ile karışmasın diye böyle."""
