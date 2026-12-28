"""Görsel yükleme ucu (uploadFile, contracts/openapi/media-jobs.yaml)."""

import uuid
from typing import Annotated

from codit_platform.auth import User, current_user
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from starlette.requests import ClientDisconnect

from media_jobs_service.application.upload_file import (
    TooManyUploadsError,
    UploadFile,
    WorkspaceDeletedError,
)
from media_jobs_service.domain.uploaded_image import MAX_UPLOAD_BYTES, ImageRejectedError
from media_jobs_service.ports.moderation import (
    ModerationBlockedError,
    ModerationUnavailableError,
    SelfHarmBlockedError,
)
from media_jobs_service.ports.unavailable import UnavailableError

_FILE = {"schema": {"type": "string", "contentMediaType": "image/*"}}
_BODY = {
    "required": True,
    "content": {"image/jpeg": _FILE, "image/png": _FILE, "image/webp": _FILE},
}


class UploadedFileBody(BaseModel):
    file_id: uuid.UUID
    width: int
    height: int


def uploads_router(upload: UploadFile, required_consents: frozenset[str]) -> APIRouter:
    router = APIRouter(prefix="/v1/workspaces/{workspace_id}/files", tags=["files"])

    async def uploader(
        workspace_id: uuid.UUID, user: Annotated[User, Depends(current_user)]
    ) -> uuid.UUID:
        """Kontrol gövde okunmadan önce yapılır. Başkasının çalışma alanı yokmuş gibi görünür."""
        if workspace_id not in user.workspace_ids:
            raise ProblemError(404, "not_found")
        if not required_consents <= user.consents:
            raise ProblemError(403, "consent_required")
        return workspace_id

    @router.post(
        "",
        operation_id="uploadFile",
        status_code=201,
        openapi_extra={"requestBody": _BODY},
    )
    async def upload_file(
        workspace: Annotated[uuid.UUID, Depends(uploader)], request: Request
    ) -> UploadedFileBody:
        data = await _read(request)
        try:
            file = await upload(workspace, data)
        except ImageRejectedError as error:
            is_unsupported = error.reason == "unsupported_file_type"
            raise ProblemError(415 if is_unsupported else 422, error.reason) from None
        except _REJECTIONS as error:
            raise _problem(error) from None
        return UploadedFileBody(file_id=file.id, width=file.width, height=file.height)

    return router


# application'ın hataları ve sözleşmedeki karşılıkları. Sıra önemli: ilk uyan sınıf kazanır.
_PROBLEMS: tuple[tuple[type[Exception], int, str], ...] = (
    # Hangi konuya takıldığı dönmüyor (#368). Tek istisna kendine zarar verme: arayüz orada
    # destek hattının numarasını da gösteriyor, mesaj yolundaki gibi.
    (SelfHarmBlockedError, 422, "content_blocked_self_harm"),
    (ModerationBlockedError, 422, "content_blocked"),
    (ModerationUnavailableError, 503, "moderation_unavailable"),
    (TooManyUploadsError, 429, "too_many_uploads"),
    (WorkspaceDeletedError, 404, "not_found"),
    (UnavailableError, 503, "service_unavailable"),
)
_REJECTIONS = tuple(kind for kind, _, _ in _PROBLEMS)


def _problem(error: Exception) -> ProblemError:
    for kind, status, code in _PROBLEMS:
        if isinstance(error, kind):
            return ProblemError(status, code)
    raise error  # _REJECTIONS bu listeden geldiği için buraya düşülmez.


async def _read(request: Request) -> bytes:
    """Gövdeyi sayarak okur. Content-Length'e güvenilmez, sınır aşılınca okuma durur."""
    data = bytearray()
    try:
        async for chunk in request.stream():
            data += chunk
            if len(data) > MAX_UPLOAD_BYTES:
                raise ProblemError(413, "file_too_large")
    except ClientDisconnect:
        # Kullanıcı yüklemeyi yarıda bıraktı. Cevabı okuyan yok, hata da değil.
        raise ProblemError(400, "request_aborted") from None
    return bytes(data)
