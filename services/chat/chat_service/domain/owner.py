"""Sohbetin sahibi: bir çalışma alanının üyesi ya da üye olmadan yazan misafir (ADR 0014)."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class Member:
    """Çalışma alanında yazan kullanıcı. Alandaki bütün sohbetleri görür."""

    workspace_id: uuid.UUID
    user_id: uuid.UUID

    @property
    def scope_id(self) -> uuid.UUID:
        """İstek anahtarları bu kimliğin altında tutulur."""
        return self.workspace_id

    @property
    def person_id(self) -> uuid.UUID:
        """Cevap isteme sınırı bu kimlikle sayılır."""
        return self.user_id


@dataclass(frozen=True)
class Guest:
    """Deneme oturumuyla yazan ziyaretçi. Yalnızca hesaba bağlanmamış sohbetlerini görür."""

    trial_session_id: uuid.UUID

    @property
    def scope_id(self) -> uuid.UUID:
        return self.trial_session_id

    @property
    def person_id(self) -> uuid.UUID:
        return self.trial_session_id


Owner = Member | Guest
