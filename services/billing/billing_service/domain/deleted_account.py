"""Silinen hesap. Kullanıcının birden çok çalışma alanı olabilir."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class DeletedAccount:
    user_id: uuid.UUID
    workspace_ids: tuple[uuid.UUID, ...]
