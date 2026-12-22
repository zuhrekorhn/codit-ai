"""/v1/admin/system-prompts uçları. Sözleşmesi contracts/openapi/model.yaml."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, Field

from model_service.api.admin_common import CurrentActor, problems
from model_service.api.admin_models import TryResultBody
from model_service.application.manage_prompts import ManagePrompts
from model_service.application.try_model import Ask, TryModel
from model_service.domain.pricing import SEARCH_PROMPT_TOKENS, SYSTEM_PROMPT_TOKENS
from model_service.domain.system_prompt import (
    IMAGE_PROMPT_TOKENS,
    PromptNotFoundError,
    PromptVersion,
    version_number,
)

NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Sürüm yok."}}

Version = Annotated[str, Path(pattern=r"^v[1-9][0-9]*$")]


class SystemPromptBody(BaseModel):
    version: str
    text: str
    search_text: str | None
    image_text: str | None
    note: str
    eval_note: str | None
    tokens: int
    search_tokens: int | None
    image_tokens: int | None
    is_live: bool
    was_live: bool
    created_by: uuid.UUID | None
    created_at: datetime
    last_published_at: datetime | None

    @classmethod
    def of(cls, prompt: PromptVersion) -> "SystemPromptBody":
        return cls(
            version=prompt.version,
            text=prompt.text,
            search_text=prompt.search_text,
            image_text=prompt.image_text,
            note=prompt.note,
            eval_note=prompt.eval_note,
            tokens=prompt.tokens,
            search_tokens=prompt.search_tokens,
            image_tokens=prompt.image_tokens,
            is_live=prompt.is_live,
            was_live=prompt.was_live,
            created_by=prompt.created_by,
            created_at=prompt.created_at,
            last_published_at=prompt.last_published_at,
        )


class SystemPromptListBody(BaseModel):
    items: list[SystemPromptBody]
    max_tokens: int
    max_search_tokens: int
    max_image_tokens: int


class CreatePromptBody(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    search_text: Annotated[str, Field(max_length=8000)] | None = None
    image_text: Annotated[str, Field(max_length=8000)] | None = None
    note: str = Field(min_length=1, max_length=500)


class TryPromptBody(BaseModel):
    model_id: uuid.UUID
    question: str = Field(min_length=1, max_length=2000)
    web_search: bool = False


class EvalNoteBody(BaseModel):
    eval_note: str = Field(min_length=1, max_length=2000)


def _number(version: str) -> int:
    number = version_number(version)
    if number is None:
        # Adresin biçimini FastAPI zaten denetledi, buraya gelinmez.
        raise PromptNotFoundError
    return number


def admin_prompts_router(prompts: ManagePrompts, try_model: TryModel) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/system-prompts", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("", operation_id="adminListSystemPrompts")
    async def list_prompts() -> SystemPromptListBody:
        found = await prompts.all()
        items = [SystemPromptBody.of(prompt) for prompt in found]
        return SystemPromptListBody(
            items=items,
            max_tokens=SYSTEM_PROMPT_TOKENS,
            max_search_tokens=SEARCH_PROMPT_TOKENS,
            max_image_tokens=IMAGE_PROMPT_TOKENS,
        )

    @router.post("", operation_id="adminCreateSystemPrompt", status_code=201)
    async def create_prompt(actor: CurrentActor, body: CreatePromptBody) -> SystemPromptBody:
        with problems():
            prompt = await prompts.create(
                actor, body.text, body.search_text, body.image_text, body.note
            )
        return SystemPromptBody.of(prompt)

    @router.get("/{version}", operation_id="adminGetSystemPrompt", responses=NOT_FOUND)
    async def get_prompt(version: Version) -> SystemPromptBody:
        with problems():
            return SystemPromptBody.of(await prompts.one(_number(version)))

    @router.patch("/{version}", operation_id="adminUpdateSystemPrompt", responses=NOT_FOUND)
    async def note_eval(
        actor: CurrentActor, version: Version, body: EvalNoteBody
    ) -> SystemPromptBody:
        with problems():
            prompt = await prompts.note_eval(actor, _number(version), body.eval_note)
        return SystemPromptBody.of(prompt)

    @router.post("/{version}/publish", operation_id="adminPublishSystemPrompt", responses=NOT_FOUND)
    async def publish(actor: CurrentActor, version: Version) -> SystemPromptBody:
        with problems():
            return SystemPromptBody.of(await prompts.publish(actor, _number(version)))

    @router.post("/{version}/try", operation_id="adminTrySystemPrompt", responses=NOT_FOUND)
    async def try_prompt(version: Version, body: TryPromptBody) -> TryResultBody:
        """Deneme bir değişiklik değildir, denetim kaydına yazılmaz. Ücreti usage'a gider."""
        with problems():
            text = await prompts.text_to_try(_number(version), web_search=body.web_search)
            ask = Ask(text, body.question, body.web_search)
            result = await try_model(body.model_id, ask=ask)
        return TryResultBody.model_validate(result)

    return router
