"""Her isteği onaylayan sahte kredi (ports/credits.py). Faz 5'te billing istemcisi yerine geçer."""

import uuid


class ApprovingCredits:
    async def reserve(
        self, workspace_id: uuid.UUID, answer_id: uuid.UUID, estimated_cost: int
    ) -> uuid.UUID | None:
        # Rezerv gerçekten açılmadığı için kimliği de yok. SCHEMA ve olaylar bunu kabul ediyor.
        return None

    async def cancel(self, reservation_id: uuid.UUID | None) -> None:
        return None
