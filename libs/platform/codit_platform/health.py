"""Her servisin açtığı GET /health ucu.

Docker ve Traefik bu uca bakarak servisin ayakta olup olmadığını anlar.
Uç işletme içindir, Traefik onu dışarıya açmaz (contracts/openapi/README.md).
"""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


health_router = APIRouter()


@health_router.get("/health", include_in_schema=False)
def health() -> HealthResponse:
    return HealthResponse()
