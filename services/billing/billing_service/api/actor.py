"""İşlemi yapan yönetici, denetim kaydına yazılır."""

from typing import Annotated

from codit_platform.auth import User, current_admin
from fastapi import Depends

from billing_service.domain.manual_credit import Actor


async def _actor(admin: Annotated[User, Depends(current_admin)]) -> Actor:
    return Actor(admin.user_id, admin.roles)


CurrentActor = Annotated[Actor, Depends(_actor)]
