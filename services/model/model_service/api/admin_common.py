"""Admin uçlarının ortak parçaları: işlemi yapan kişi ve hataların HTTP karşılığı."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any

from codit_platform.auth import User, current_admin
from codit_platform.problems import ProblemError
from fastapi import Depends

from model_service.domain.eval_reading import (
    EvalReadingFinishedError,
    EvalReadingNotFoundError,
    EvalReadingReversedError,
    EvalReadingUnfinishedError,
    EvalRunIncompleteError,
)
from model_service.domain.eval_run import (
    EvalBudgetExceededError,
    EvalRunNotFoundError,
    EvalSetChangedError,
    IdempotencyKeyReusedError,
)
from model_service.domain.known_model import PriceSourceUnreachableError
from model_service.domain.managed_model import (
    Actor,
    GatewayModelTakenError,
    InvalidFieldError,
    KindMismatchError,
    ModelCodeTakenError,
    ModelNotFoundError,
)
from model_service.domain.managed_rule import (
    ModelNotActiveError,
    RuleNotFoundError,
    RuleRequiredError,
)
from model_service.domain.model_change import (
    FieldLockedError,
    ImageOptionsIncompleteError,
    ModelInUseError,
)
from model_service.domain.model_try import TryUnavailableError
from model_service.domain.moderation_topic import (
    LevelNotSupportedError,
    TopicNotFoundError,
    TopicProtectedError,
)
from model_service.domain.price_change import (
    PriceChangeNotFoundError,
    PriceChangeOutdatedError,
)
from model_service.domain.price_history import (
    PriceAlreadyEffectiveError,
    PriceExistsError,
    PriceNotFoundError,
    ValidFromInPastError,
)
from model_service.domain.provider_change import (
    ModelNotOpenedError,
    ModelsWouldCloseError,
    ProviderInUseError,
)
from model_service.domain.provider_key import (
    InvalidProviderKeyError,
    ProviderKeyAlreadySavedError,
    ProviderKeyNameTakenError,
    ProviderKeyNotFoundError,
    ProviderKeyRejectedError,
    ProviderKeysFullError,
    ProviderUnreachableError,
)
from model_service.domain.system_prompt import (
    AlreadyLiveError,
    EvalLockedError,
    EvalMissingError,
    PromptNotFoundError,
    PromptTooLongError,
)

NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Model yok."}}


async def _actor(admin: Annotated[User, Depends(current_admin)]) -> Actor:
    return Actor(admin.user_id, admin.roles)


CurrentActor = Annotated[Actor, Depends(_actor)]


# Hatanın durum kodu ve adı. Ek alan taşıyan hatalar problems içinde ayrıca yazılır.
_PROBLEMS: dict[type[Exception], tuple[int, str]] = {
    ModelNotFoundError: (404, "not_found"),
    ModelCodeTakenError: (409, "model_code_taken"),
    GatewayModelTakenError: (409, "gateway_model_taken"),
    KindMismatchError: (422, "kind_mismatch"),
    FieldLockedError: (422, "field_locked"),
    PriceNotFoundError: (404, "not_found"),
    PriceExistsError: (409, "price_exists"),
    PriceAlreadyEffectiveError: (409, "price_already_effective"),
    ValidFromInPastError: (422, "valid_from_in_past"),
    PriceChangeNotFoundError: (404, "not_found"),
    PriceChangeOutdatedError: (409, "price_change_outdated"),
    ModelNotActiveError: (422, "model_not_active"),
    RuleNotFoundError: (404, "not_found"),
    RuleRequiredError: (409, "rule_required"),
    TryUnavailableError: (503, "service_unavailable"),
    PromptNotFoundError: (404, "not_found"),
    AlreadyLiveError: (409, "already_live"),
    EvalLockedError: (409, "eval_locked"),
    EvalMissingError: (422, "eval_missing"),
    EvalRunNotFoundError: (404, "not_found"),
    EvalSetChangedError: (409, "eval_set_changed"),
    EvalRunIncompleteError: (409, "eval_run_incomplete"),
    EvalReadingNotFoundError: (404, "not_found"),
    EvalReadingReversedError: (409, "eval_reading_reversed"),
    EvalReadingFinishedError: (409, "eval_reading_finished"),
    EvalReadingUnfinishedError: (409, "eval_reading_unfinished"),
    EvalBudgetExceededError: (422, "eval_budget_exceeded"),
    IdempotencyKeyReusedError: (422, "idempotency_key_reused"),
    ProviderKeyRejectedError: (422, "provider_key_rejected"),
    ProviderKeyNotFoundError: (404, "not_found"),
    ModelNotOpenedError: (409, "model_not_opened"),
    ProviderKeysFullError: (409, "provider_keys_full"),
    ProviderKeyAlreadySavedError: (409, "provider_key_already_saved"),
    ProviderKeyNameTakenError: (409, "provider_key_name_taken"),
    ProviderUnreachableError: (503, "provider_unreachable"),
    PriceSourceUnreachableError: (503, "service_unavailable"),
    TopicNotFoundError: (404, "not_found"),
    # Çocukların istismarı kapatılamaz ve kademesi seçilemez. İstek sessizce yok sayılmıyor,
    # çünkü panelde düğmeyi gören yönetici kapattığını sanmamalı.
    TopicProtectedError: (422, "topic_protected"),
    LevelNotSupportedError: (422, "level_not_supported"),
}


@contextmanager
def problems() -> Iterator[None]:
    try:
        yield
    except ModelInUseError as error:
        extra = {"used_in_rules": list(error.task_types)}
        raise ProblemError(409, "model_in_use", extra=extra) from None
    except (ProviderInUseError, ModelsWouldCloseError) as error:
        used = [
            {"model_id": str(model.id), "used_in_rules": list(model.used_in_rules)}
            for model in error.models
        ]
        in_rules = isinstance(error, ProviderInUseError)
        code = "provider_in_use" if in_rules else "models_would_close"
        raise ProblemError(409, code, extra={"models": used}) from None
    except ImageOptionsIncompleteError as error:
        rows = [{"aspect": aspect, "quality": quality} for aspect, quality in error.rows]
        raise ProblemError(422, "image_options_incomplete", extra={"rows": rows}) from None
    except PromptTooLongError as error:
        sizes = {"field": error.field, "tokens": error.tokens, "max_tokens": error.max_tokens}
        raise ProblemError(422, "prompt_too_long", extra=sizes) from None
    except InvalidFieldError as error:
        errors = [{"field": error.field, "code": "invalid"}]
        raise ProblemError(422, "validation_failed", extra={"errors": errors}) from None
    except InvalidProviderKeyError:
        errors = [{"field": "api_key", "code": "invalid"}]
        raise ProblemError(422, "validation_failed", extra={"errors": errors}) from None
    except tuple(_PROBLEMS) as error:
        raise ProblemError(*_PROBLEMS[type(error)]) from None
