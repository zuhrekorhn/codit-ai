"""Silinmiş hesap ve sohbetlerinin ne zaman kalıcı silineceği (services/chat/SCHEMA.md)."""

import uuid
from dataclasses import dataclass
from datetime import timedelta

# Hesap silmede geri alma yoktur. Bu süre, akan cevabın durup son halini yazabilmesi içindir.
# Bekçi görevin cevabı kapattığı süreden (7 dakika) uzun olmalı.
DELETED_ACCOUNT_KEPT_FOR = timedelta(minutes=10)


@dataclass(frozen=True)
class DeletedAccount:
    """Hesabını silen kullanıcı ve onunla birlikte kapanan çalışma alanları."""

    user_id: uuid.UUID
    workspace_ids: tuple[uuid.UUID, ...]
