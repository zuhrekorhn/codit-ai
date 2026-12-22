"""/v1/admin/eval-readings uçları. Sözleşmesi contracts/openapi/model.yaml.

Cevaplarda sınav kimliği, model, tutar ve süre yoktur. Olsaydı okuma kör olmazdı.
"""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict

from model_service.api.admin_common import CurrentActor, problems
from model_service.application.read_evals import OpenReading, ReadEvals
from model_service.domain.eval_reading import Decision

NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Okuma yok."}}
CONFLICT: dict[int | str, dict[str, Any]] = {
    409: {"description": "Okumanın ya da sınavların durumu buna izin vermiyor."}
}


class ReadingItemBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: Literal["pair", "fact"]
    prompt: str
    expected: list[str]
    left: str
    right: str | None
    decision: Decision | None


class ComparedRunsBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    baseline_run_id: uuid.UUID
    challenger_run_id: uuid.UUID


class ReadingBody(BaseModel):
    id: uuid.UUID
    eval_set: str
    created_at: datetime
    finished_at: datetime | None
    # Bitene kadar None. Sınav kimliğinden modelin adı bulunabilirdi.
    compared_runs: ComparedRunsBody | None
    items: list[ReadingItemBody]

    @classmethod
    def of(cls, opened: OpenReading) -> "ReadingBody":
        return cls(
            id=opened.reading.id,
            eval_set=opened.eval_set,
            created_at=opened.reading.created_at,
            finished_at=opened.reading.finished_at,
            compared_runs=(
                None
                if opened.reading.finished_at is None
                else ComparedRunsBody.model_validate(opened.reading)
            ),
            items=[ReadingItemBody.model_validate(item) for item in opened.items],
        )


class StartReadingBody(BaseModel):
    baseline_run_id: uuid.UUID
    challenger_run_id: uuid.UUID


class DecisionBody(BaseModel):
    decision: Decision


def admin_eval_readings_router(evals: ReadEvals) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/eval-readings", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.post("", operation_id="adminStartEvalReading", status_code=201, responses=CONFLICT)
    async def start_reading(actor: CurrentActor, body: StartReadingBody) -> ReadingBody:
        with problems():
            opened = await evals.start(actor, body.baseline_run_id, body.challenger_run_id)
        return ReadingBody.of(opened)

    @router.get("/{reading_id}", operation_id="adminGetEvalReading", responses=NOT_FOUND | CONFLICT)
    async def get_reading(reading_id: uuid.UUID) -> ReadingBody:
        with problems():
            return ReadingBody.of(await evals.one(reading_id))

    @router.put(
        "/{reading_id}/decisions/{item_id}",
        operation_id="adminDecideEvalReading",
        status_code=204,
        responses=NOT_FOUND | CONFLICT,
    )
    async def decide(
        actor: CurrentActor,
        reading_id: uuid.UUID,
        item_id: Annotated[str, Path(min_length=1, max_length=200)],
        body: DecisionBody,
    ) -> None:
        with problems():
            await evals.decide(actor, reading_id, item_id, body.decision)

    @router.post(
        "/{reading_id}/finish",
        operation_id="adminFinishEvalReading",
        responses=NOT_FOUND | CONFLICT,
    )
    async def finish(actor: CurrentActor, reading_id: uuid.UUID) -> ReadingBody:
        with problems():
            return ReadingBody.of(await evals.finish(actor, reading_id))

    return router
