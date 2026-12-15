"""Profillerin PostgreSQL'de saklanması (ports/profiles.py arayüzünün gerçek hali)."""

from codit_platform.outbox import write_event
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from account_service.adapters.tables import outbox, users, workspace_members, workspaces
from account_service.adapters.trials import claim_trial
from account_service.domain.profile import Membership, NewProfile, Profile, UserRegistered


class SqlProfileRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def by_subject(self, subject: str) -> Profile | None:
        async with AsyncSession(self._engine) as session:
            user = (
                await session.execute(select(users).where(users.c.keycloak_sub == subject))
            ).one_or_none()
            if user is None:
                return None
            rows = await session.execute(
                select(workspaces.c.id, workspaces.c.name, workspaces.c.kind)
                .add_columns(workspace_members.c.role)
                .join(workspace_members, workspace_members.c.workspace_id == workspaces.c.id)
                .where(workspace_members.c.user_id == user.id)
                .order_by(workspaces.c.created_at, workspaces.c.id)
            )
            return Profile(
                user_id=user.id,
                display_name=user.display_name,
                created_at=user.created_at,
                memberships=tuple(Membership(*row) for row in rows),
                deleted_at=user.deleted_at,
            )

    async def add(self, profile: NewProfile, event: UserRegistered) -> bool:
        workspace = profile.workspace
        async with AsyncSession(self._engine) as session, session.begin():
            # Profil bu arada açıldıysa UNIQUE hatası yerine boş cevap gelir. Hata olsaydı
            # PostgreSQL metnine keycloak_sub değerini yazardı, o da log'a düşerdi.
            inserted = await session.execute(
                insert(users)
                .values(
                    id=profile.user_id,
                    keycloak_sub=profile.subject,
                    display_name=profile.display_name,
                )
                .on_conflict_do_nothing(index_elements=[users.c.keycloak_sub])
                .returning(users.c.id)
            )
            if inserted.one_or_none() is None:
                return False
            await session.execute(
                insert(workspaces).values(
                    id=workspace.workspace_id,
                    name=workspace.name,
                    kind=workspace.kind,
                    created_by=profile.user_id,
                )
            )
            await session.execute(
                insert(workspace_members).values(
                    workspace_id=workspace.workspace_id,
                    user_id=profile.user_id,
                    role=workspace.role,
                )
            )
            trial = event.trial_session_id
            # Oturum bu arada başka bir hesaba bağlandıysa olayda da yer almaz.
            if trial is not None and not await claim_trial(session, trial, profile.user_id):
                trial = None
            await write_event(
                session,
                outbox,
                event_type="user.registered",
                event_version=1,
                payload={
                    "user_id": str(event.user_id),
                    "workspace_id": str(event.workspace_id),
                    "trial_session_id": None if trial is None else str(trial),
                },
            )
        return True
