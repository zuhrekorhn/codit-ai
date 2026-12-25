"""Dosyanın kendisi (getFileContent, contracts/openapi/media-jobs.yaml).

İmzalı ya da herkese açık bir adres yoktur. Tarayıcı dosyayı kendi sitemizin adresinden, oturum
çereziyle ister, istek arayüzün sunucusundan ve gateway'den geçer (ADR 0015).
"""

import uuid
from typing import Annotated

from codit_platform.auth import User, current_user
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Query, Request, Response

from media_jobs_service.application.errors import MediaFileNotFoundError
from media_jobs_service.application.read_file import ReadFile
from media_jobs_service.application.resize_file import ResizeFile
from media_jobs_service.domain.image_file import MAX_RESIZED_SIDE, MIN_RESIZED_SIDE
from media_jobs_service.ports.image_resizer import ImageNotResizableError
from media_jobs_service.ports.unavailable import UnavailableError

# Dosya doğrudan açılsa bile içinde betik çalışmaz, başka bir site onu kendi sayfasına gömemez.
# Dosya değişmez. Tarayıcı onu 5 dakika saklar, ortak bir bilgisayarda çıkıştan sonra kalan kopya
# da bununla sınırlı kalır.
HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "sandbox; default-src 'none'",
    "Cache-Control": "private, max-age=300",
    "Cross-Origin-Resource-Policy": "same-origin",
}
_IMAGES: dict[str, dict[str, object]] = {"image/png": {}, "image/jpeg": {}, "image/webp": {}}

Side = Annotated[int | None, Query(ge=MIN_RESIZED_SIDE, le=MAX_RESIZED_SIDE)]


async def _not_a_guest(request: Request) -> None:
    """Misafirin dosyası yoktur. Misafir oturumuyla gelen istek, token'a bakılmadan 404 alır.

    Başlık parametre olarak bildirilmez, çünkü uç onu okumaz, yalnızca varlığına bakar.
    """
    if "authorization" not in request.headers and "x-trial-token" in request.headers:
        raise ProblemError(404, "not_found")


def _size(width: Side = None, height: Side = None) -> tuple[int, int] | None:
    """İstenen boyut. İkisi de yoksa özgün görsel istenmiştir, yalnızca biri gelirse hatadır."""
    if width is not None and height is not None:
        return width, height
    if width is None and height is None:
        return None
    missing = "width" if width is None else "height"
    errors = [{"field": missing, "code": "required"}]
    raise ProblemError(422, "validation_failed", extra={"errors": errors})


def files_router(read_file: ReadFile, resize_file: ResizeFile) -> APIRouter:
    router = APIRouter(prefix="/v1/workspaces/{workspace_id}/files", tags=["files"])

    @router.get(
        "/{file_id}/content",
        operation_id="getFileContent",
        response_class=Response,
        responses={200: {"content": _IMAGES, "description": "Dosyanın baytları."}},
        dependencies=[Depends(_not_a_guest)],
    )
    async def content(
        workspace_id: uuid.UUID,
        file_id: uuid.UUID,
        user: Annotated[User, Depends(current_user)],
        size: Annotated[tuple[int, int] | None, Depends(_size)],
        download: bool = False,
    ) -> Response:
        # Başka çalışma alanının dosyası var olsa da yokmuş gibi görünür.
        if workspace_id not in user.workspace_ids:
            raise ProblemError(404, "not_found")
        try:
            if size is None:
                found = await read_file(workspace_id, file_id)
            else:
                found = await resize_file(workspace_id, file_id, size)
        except MediaFileNotFoundError:
            raise ProblemError(404, "not_found") from None
        except ImageNotResizableError:
            raise ProblemError(422, "image_not_resizable") from None
        except UnavailableError:
            raise ProblemError(503, "service_unavailable") from None
        headers = dict(HEADERS)
        if download:
            name = f"{file_id}" if size is None else f"{file_id}-{size[0]}x{size[1]}"
            headers["Content-Disposition"] = f'attachment; filename="{name}.{found.extension}"'
        return Response(found.content, media_type=found.content_type, headers=headers)

    return router
