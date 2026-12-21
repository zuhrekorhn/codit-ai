"""Dosyanın kendisi (getFileContent, contracts/openapi/media-jobs.yaml).

İmzalı ya da herkese açık bir adres yoktur. Tarayıcı dosyayı kendi sitemizin adresinden, oturum
çereziyle ister, istek arayüzün sunucusundan ve gateway'den geçer (ADR 0015).
"""

import uuid
from typing import Annotated

from codit_platform.auth import User, current_user
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Request, Response

from media_jobs_service.application.errors import MediaFileNotFoundError
from media_jobs_service.application.read_file import ReadFile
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


async def _not_a_guest(request: Request) -> None:
    """Misafirin dosyası yoktur. Misafir oturumuyla gelen istek, token'a bakılmadan 404 alır.

    Başlık parametre olarak bildirilmez, çünkü uç onu okumaz, yalnızca varlığına bakar.
    """
    if "authorization" not in request.headers and "x-trial-token" in request.headers:
        raise ProblemError(404, "not_found")


def files_router(read_file: ReadFile) -> APIRouter:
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
        download: bool = False,
    ) -> Response:
        # Başka çalışma alanının dosyası var olsa da yokmuş gibi görünür.
        if workspace_id not in user.workspace_ids:
            raise ProblemError(404, "not_found")
        try:
            found = await read_file(workspace_id, file_id)
        except MediaFileNotFoundError:
            raise ProblemError(404, "not_found") from None
        except UnavailableError:
            raise ProblemError(503, "service_unavailable") from None
        headers = dict(HEADERS)
        if download:
            headers["Content-Disposition"] = f'attachment; filename="{file_id}.{found.extension}"'
        return Response(found.content, media_type=found.content_type, headers=headers)

    return router
