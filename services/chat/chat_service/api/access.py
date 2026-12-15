"""İstekteki çalışma alanına kimin ulaşabileceği."""

import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from codit_platform.auth import User, current_user
from codit_platform.problems import ProblemError
from fastapi import Depends

from chat_service.domain.owner import Member


async def workspace_access(
    workspace_id: uuid.UUID, user: Annotated[User, Depends(current_user)]
) -> Member:
    # 403 dönseydi, başkasının çalışma alanının var olduğu anlaşılırdı.
    if workspace_id not in user.workspace_ids:
        raise ProblemError(404, "not_found")
    return Member(workspace_id, user.user_id)


WorkspaceAccess = Annotated[Member, Depends(workspace_access)]


def consented_access(required: frozenset[str]) -> Callable[..., Awaitable[Member]]:
    """Yeni cevap isteyen uçlar içindir: zorunlu onayların hepsini de arar (ADR 0013)."""

    async def dependency(
        access: WorkspaceAccess, user: Annotated[User, Depends(current_user)]
    ) -> Member:
        if not required <= user.consents:
            raise ProblemError(403, "consent_required")
        return access

    return dependency
