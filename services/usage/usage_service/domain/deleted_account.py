"""Silinmiş hesap ve kimliğinin yerine yazılan sabit (services/usage/SCHEMA.md, Hesap silme)."""

import uuid
from dataclasses import dataclass

# Silinen her hesabın user_id ve workspace_id alanlarına bu yazılır. Alanlar boşaltılmaz,
# çünkü boş workspace_id ücretsiz deneme demektir. account bu kimliği hiç üretmez.
DELETED_ACCOUNT_ID = uuid.UUID("ffffffff-ffff-ffff-ffff-ffffffffffff")


@dataclass(frozen=True)
class DeletedAccount:
    """Hesabını silen kullanıcı ve onunla birlikte kapanan çalışma alanları."""

    user_id: uuid.UUID
    workspace_ids: tuple[uuid.UUID, ...]
