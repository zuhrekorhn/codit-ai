"""İstekteki çalışma alanına kimin ulaşabileceği."""

import uuid
from dataclasses import dataclass
from typing import Annotated

from codit_platform.auth import User, current_user
from codit_platform.problems import ProblemError
from fastapi import Depends


@dataclass(frozen=True)
class Access:
    """Çalışma alanına girebildiği doğrulanmış kullanıcı."""

    workspace_id: uuid.UUID
    user_id: uuid.UUID


async def workspace_access(
    workspace_id: uuid.UUID, user: Annotated[User, Depends(current_user)]
) -> Access:
    # 403 dönseydi, başkasının çalışma alanının var olduğu anlaşılırdı.
    if workspace_id not in user.workspace_ids:
        raise ProblemError(404, "not_found")
    return Access(workspace_id, user.user_id)


WorkspaceAccess = Annotated[Access, Depends(workspace_access)]
