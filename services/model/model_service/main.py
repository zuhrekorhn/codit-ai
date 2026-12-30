"""Bağımlılıkları birbirine bağlar ve FastAPI uygulamasını kurar."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
from codit_platform.audit_router import audit_logs_router
from codit_platform.auth import TokenVerifier, add_auth
from codit_platform.db import create_engine
from codit_platform.health import health_router
from codit_platform.http_client import ServiceClient
from codit_platform.log import configure_logging
from codit_platform.problems import add_problem_handlers
from codit_platform.ready import ready_router
from codit_platform.status import status_router
from codit_platform.telemetry import configure_telemetry
from fastapi import FastAPI

from model_service.adapters.audit_topics import AUDIT_TOPICS
from model_service.adapters.cancellations import RedisCancellations
from model_service.adapters.catalog import SqlCatalog
from model_service.adapters.claims import RedisClaims
from model_service.adapters.eval_readings import SqlEvalReadings
from model_service.adapters.eval_runs import SqlEvalRuns
from model_service.adapters.eval_sets import FileEvalSets
from model_service.adapters.key_rests import RedisKeyRests
from model_service.adapters.litellm import LiteLLMGateway
from model_service.adapters.litellm_images import LiteLLMImages
from model_service.adapters.litellm_key_models import LiteLLMKeyModels
from model_service.adapters.litellm_known_models import LiteLLMKnownModels
from model_service.adapters.litellm_moderation import LiteLLMModeration
from model_service.adapters.litellm_provider_keys import LiteLLMProviderKeys
from model_service.adapters.managed_models import SqlManagedModels
from model_service.adapters.managed_prices import SqlManagedPrices
from model_service.adapters.managed_prompts import SqlManagedPrompts
from model_service.adapters.managed_rules import SqlManagedRules
from model_service.adapters.media_catalog import SqlMediaCatalog
from model_service.adapters.moderation_blocks import SqlModerationBlocks
from model_service.adapters.moderation_topics import SqlModerationTopics
from model_service.adapters.openrouter_prices import OpenRouterPrices
from model_service.adapters.price_decisions import SqlPriceDecisions
from model_service.adapters.provider_key_check import HttpProviderKeyCheck
from model_service.adapters.provider_key_history import SqlProviderKeyHistory
from model_service.adapters.provider_key_names import SqlProviderKeyNames
from model_service.adapters.spendings import RedisSpendings
from model_service.adapters.system_prompts import SqlLivePrompt
from model_service.adapters.tables import audit_logs, outbox
from model_service.adapters.thinking_counts import SqlThinkingCounts
from model_service.adapters.try_events import SqlRouteEvents, SqlSummaryEvents, SqlTryEvents
from model_service.api.admin_eval_comparisons import admin_eval_comparisons_router
from model_service.api.admin_eval_readings import admin_eval_readings_router
from model_service.api.admin_eval_runs import admin_eval_runs_router, admin_eval_sets_router
from model_service.api.admin_known_models import admin_known_models_router
from model_service.api.admin_models import admin_models_router
from model_service.api.admin_moderation_blocks import admin_moderation_blocks_router
from model_service.api.admin_moderation_topics import admin_moderation_topics_router
from model_service.api.admin_price_changes import admin_price_changes_router
from model_service.api.admin_prices import admin_prices_router
from model_service.api.admin_prompts import admin_prompts_router
from model_service.api.admin_provider_keys import admin_provider_keys_router
from model_service.api.admin_providers import admin_providers_router
from model_service.api.admin_rules import admin_rules_router
from model_service.api.completions import (
    cancel_router,
    completion_router,
    estimate_router,
    route_router,
    spending_router,
    summarize_router,
)
from model_service.api.internal_moderation import internal_moderation_router
from model_service.api.media import media_router
from model_service.api.models import models_router
from model_service.application.browse_models import BrowseModels
from model_service.application.browse_moderation_blocks import BrowseModerationBlocks
from model_service.application.cancel_completion import CancelCompletion
from model_service.application.check_moderation import CheckModeration
from model_service.application.choose_key import KeyChooser
from model_service.application.compare_evals import CompareEvals
from model_service.application.completion_spending import ReadSpending
from model_service.application.create_completion import CreateCompletion
from model_service.application.estimate_completion import EstimateCompletion
from model_service.application.estimate_media import EstimateMedia
from model_service.application.list_known_models import ListKnownModels
from model_service.application.manage_eval_runs import ManageEvalRuns
from model_service.application.manage_models import ManageModels
from model_service.application.manage_moderation_topics import ManageModerationTopics
from model_service.application.manage_prices import ManagePrices
from model_service.application.manage_prompts import ManagePrompts
from model_service.application.manage_provider_keys import ManageProviderKeys
from model_service.application.manage_rules import ManageRules
from model_service.application.read_evals import ReadEvals
from model_service.application.report_media_key import ReportMediaKey
from model_service.application.route_message import RouteMessage
from model_service.application.summarize_conversation import SummarizeConversation
from model_service.application.try_model import TryModel
from model_service.config import ModelApiSettings
from model_service.domain.eval_run import EvalLimits

# uvicorn akan cevapları 30 saniye bekler, sonra keser. İkisinin toplamı compose.yaml'daki
# stop_grace_period'dan (40 sn) kısa kalmalı.
SPENDING_CLOSE_SECONDS = 5.0


def create_app(
    settings: ModelApiSettings,
    *,
    litellm_transport: httpx2.AsyncBaseTransport | None = None,
    provider_transport: httpx2.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Uygulamayı verilen ayarlarla kurar. Dışarıdaki servislere ilk istekte bağlanır.

    litellm_transport ve provider_transport yalnızca testlerde verilir. Biri LiteLLM'in, öbürü
    dışarıdaki sunucuların (anahtarın denendiği sağlayıcılar ve ikinci fiyat kaynağı) yerine geçer.
    """
    engine = create_engine(
        settings.database_url.get_secret_value(), max_connections=settings.db_max_connections
    )
    keycloak = ServiceClient("keycloak", str(settings.keycloak_url))
    claims = RedisClaims(settings.redis_url.get_secret_value())
    cancellations = RedisCancellations(settings.redis_url.get_secret_value())
    spendings = RedisSpendings(settings.redis_url.get_secret_value())
    key_rests = RedisKeyRests(settings.redis_url.get_secret_value())

    def litellm_gateway() -> LiteLLMGateway:
        return LiteLLMGateway(
            str(settings.litellm_url),
            settings.litellm_key.get_secret_value(),
            silence_timeout=settings.silence_timeout_seconds,
            transport=litellm_transport,
        )

    litellm = litellm_gateway()
    # Admin'in denemeleri ayrı bağlantıdan gider. Aynı devre kesici kullanılsaydı başarısız
    # denemeler modeli kullanıcılara da kapatırdı.
    admin_litellm = litellm_gateway()
    # Yönlendirici sık sık süre sınırında kesilebilir. Onun devresi açılınca aynı model sohbette
    # çalışmaya devam eder.
    router_litellm = litellm_gateway()
    # Uzun süren özetler de sohbetin devresini açmasın.
    summary_litellm = litellm_gateway()
    admin_images = LiteLLMImages(
        str(settings.litellm_url),
        settings.litellm_key.get_secret_value(),
        transport=litellm_transport,
    )
    # Denetimin devresi ayrı açılır: denetim servisinin çökmesi cevap üretmeyi durdurmamalı.
    moderation = LiteLLMModeration(
        str(settings.litellm_url),
        settings.litellm_key.get_secret_value(),
        transport=litellm_transport,
    )
    known_models = LiteLLMKnownModels(
        str(settings.litellm_url),
        settings.litellm_key.get_secret_value(),
        transport=litellm_transport,
    )
    key_models = LiteLLMKeyModels(
        str(settings.litellm_url),
        settings.litellm_key.get_secret_value(),
        transport=litellm_transport,
    )
    provider_keys = LiteLLMProviderKeys(
        str(settings.litellm_url),
        settings.litellm_provider_keys_key.get_secret_value(),
        transport=litellm_transport,
    )
    provider_key_check = HttpProviderKeyCheck(provider_transport)
    second_prices = OpenRouterPrices(provider_transport)
    catalog = SqlCatalog(engine)
    key_names = SqlProviderKeyNames(engine)
    key_chooser = KeyChooser(key_names, key_rests)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await create_completion.close(SPENDING_CLOSE_SECONDS)
        await litellm.aclose()
        await admin_litellm.aclose()
        await router_litellm.aclose()
        await summary_litellm.aclose()
        await admin_images.aclose()
        await moderation.aclose()
        await known_models.aclose()
        await key_models.aclose()
        await provider_keys.aclose()
        await provider_key_check.aclose()
        await second_prices.aclose()
        await claims.aclose()
        await cancellations.aclose()
        await spendings.aclose()
        await key_rests.aclose()
        await keycloak.aclose()
        await engine.dispose()

    app = FastAPI(title="model", lifespan=lifespan)
    app.include_router(health_router)
    app.include_router(ready_router(engine, redis_url=settings.redis_url.get_secret_value()))
    app.include_router(
        status_router(engine, redis_url=settings.redis_url.get_secret_value(), outbox=outbox)
    )
    live_prompt = SqlLivePrompt(engine)
    app.include_router(estimate_router(EstimateCompletion(catalog, live_prompt)))
    app.include_router(
        route_router(
            RouteMessage(catalog, live_prompt, router_litellm, SqlRouteEvents(engine), key_chooser)
        )
    )
    app.include_router(
        summarize_router(
            SummarizeConversation(catalog, summary_litellm, SqlSummaryEvents(engine), key_chooser)
        )
    )
    app.include_router(
        media_router(
            EstimateMedia(SqlMediaCatalog(engine), key_chooser), ReportMediaKey(key_chooser)
        )
    )
    create_completion = CreateCompletion(
        catalog,
        claims,
        cancellations,
        spendings,
        SqlThinkingCounts(engine),
        litellm,
        live_prompt,
        key_chooser,
        fallback_silence_seconds=settings.fallback_silence_seconds,
    )
    app.include_router(completion_router(create_completion))
    app.include_router(cancel_router(CancelCompletion(cancellations)))
    app.include_router(spending_router(ReadSpending(spendings)))
    managed_models = SqlManagedModels(engine)
    app.include_router(models_router(BrowseModels(managed_models)))
    try_model = TryModel(
        managed_models,
        admin_litellm,
        admin_litellm,
        admin_images,
        SqlTryEvents(engine, settings.eval_monthly_limit),
        key_chooser,
    )
    manage_models = ManageModels(managed_models)
    app.include_router(admin_models_router(manage_models, try_model))
    app.include_router(admin_providers_router(manage_models))
    app.include_router(
        admin_provider_keys_router(
            ManageProviderKeys(
                provider_keys,
                key_names,
                key_models,
                key_rests,
                provider_key_check,
                SqlProviderKeyHistory(engine),
                manage_models,
            )
        )
    )
    app.include_router(
        admin_known_models_router(ListKnownModels(known_models, managed_models), second_prices)
    )
    app.include_router(admin_prices_router(ManagePrices(SqlManagedPrices(engine))))
    app.include_router(admin_price_changes_router(SqlPriceDecisions(engine)))
    app.include_router(admin_rules_router(ManageRules(SqlManagedRules(engine))))
    moderation_topics = SqlModerationTopics(engine)
    app.include_router(admin_moderation_topics_router(ManageModerationTopics(moderation_topics)))
    moderation_blocks = SqlModerationBlocks(engine)
    app.include_router(admin_moderation_blocks_router(BrowseModerationBlocks(moderation_blocks)))
    app.include_router(
        internal_moderation_router(
            CheckModeration(moderation_topics, moderation, moderation_blocks)
        )
    )
    managed_prompts = SqlManagedPrompts(engine)
    app.include_router(admin_prompts_router(ManagePrompts(managed_prompts), try_model))
    eval_sets, eval_runs = FileEvalSets(settings.evals_dir), SqlEvalRuns(engine)
    evals = ManageEvalRuns(
        eval_sets,
        eval_runs,
        managed_models,
        managed_prompts,
        EvalLimits(settings.eval_run_limit, settings.eval_monthly_limit),
    )
    app.include_router(admin_eval_sets_router(evals))
    app.include_router(admin_eval_runs_router(evals))
    eval_readings = SqlEvalReadings(engine)
    read_evals = ReadEvals(eval_sets, eval_runs, eval_readings)
    app.include_router(admin_eval_readings_router(read_evals))
    compare_evals = CompareEvals(read_evals, eval_readings)
    app.include_router(admin_eval_comparisons_router(compare_evals, evals.scored))
    app.include_router(
        audit_logs_router(engine, audit_logs, "/v1/admin/model/audit-logs", topics=AUDIT_TOPICS)
    )
    add_problem_handlers(app)
    add_auth(app, TokenVerifier(keycloak, issuer=settings.keycloak_issuer))
    return app


def app_from_env() -> FastAPI:
    """uvicorn'un çağırdığı fonksiyon (--factory): ayarları ortamdan okur, log ve izlemeyi kurar."""
    settings = ModelApiSettings()
    configure_logging(service="model", level=settings.log_level)
    app = create_app(settings)
    configure_telemetry(app, service="model", settings=settings)
    return app
