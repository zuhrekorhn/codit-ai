"""chat'in, mesaja eklenen görseller için çağırdığı uçlar (contracts/openapi/media-jobs.yaml)."""

import uuid
from typing import Annotated, Any

from codit_platform.auth import calling_service
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from media_jobs_service.api.uploads import UploadedFileBody
from media_jobs_service.application.check_files import MAX_FILES, CheckFiles
from media_jobs_service.application.errors import MediaFileNotFoundError
from media_jobs_service.application.read_file import ReadFile
from media_jobs_service.ports.unavailable import UnavailableError

_IMAGES: dict[str, Any] = {"image/png": {}, "image/jpeg": {}, "image/webp": {}}


class CheckFilesBody(BaseModel):
    workspace_id: uuid.UUID
    file_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=MAX_FILES)]


class CheckedFilesBody(BaseModel):
    items: list[UploadedFileBody]


def internal_files_router(check: CheckFiles, read_file: ReadFile) -> APIRouter:
    router = APIRouter(
        prefix="/internal", tags=["files"], dependencies=[Depends(calling_service("chat"))]
    )

    @router.post("/files/check", operation_id="checkFiles")
    async def check_files(body: CheckFilesBody) -> CheckedFilesBody:
        try:
            files = await check(body.workspace_id, body.file_ids)
        except UnavailableError:
            raise ProblemError(503, "service_unavailable") from None
        return CheckedFilesBody(
            items=[
                UploadedFileBody(file_id=file.id, width=file.width, height=file.height)
                for file in files
            ]
        )

    @router.get(
        "/workspaces/{workspace_id}/files/{file_id}/content",
        operation_id="readFileForAnswer",
        response_class=Response,
        responses={200: {"content": _IMAGES, "description": "Dosyanın baytları."}},
    )
    async def read_file_for_answer(workspace_id: uuid.UUID, file_id: uuid.UUID) -> Response:
        try:
            found = await read_file(workspace_id, file_id)
        except MediaFileNotFoundError:
            raise ProblemError(404, "not_found") from None
        except UnavailableError:
            raise ProblemError(503, "service_unavailable") from None
        return Response(found.content, media_type=found.content_type)

    return router
