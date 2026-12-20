"""Bir çalışma alanının kime ait olduğu. Panel kredi işlemlerinin yanında bunu yazar."""

import uuid
from dataclasses import dataclass

from account_service.domain.profile import WorkspaceKind


@dataclass(frozen=True)
class OwnedWorkspace:
    workspace_id: uuid.UUID
    kind: WorkspaceKind
    name: str
    owner_id: uuid.UUID
    owner_name: str
    owner_is_deleted: bool
