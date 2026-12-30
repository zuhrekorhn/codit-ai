"""Bağımlılıkları birbirine bağlar ve FastAPI uygulamasını kurar."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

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

from usage_service.adapters.key_reports import SqlKeyReports
from usage_service.adapters.performance_reports import SqlPerformanceReports
from usage_service.adapters.system_probes import HttpSystemProbes, ProbeUrls
from usage_service.adapters.trial_reports import SqlTrialReports
from usage_service.adapters.usage_reports import SqlUsageReports
from usage_service.adapters.usage_requests import SqlUsageRequests
from usage_service.adapters.workspace_reports import SqlWorkspaceReports
from usage_service.api.key_usage import key_usage_router
from usage_service.api.performance import performance_router
from usage_service.api.system_health import system_health_router
from usage_service.api.trial_usage import trial_usage_router
from usage_service.api.usage_reports import usage_reports_router
from usage_service.api.usage_requests import usage_requests_router
from usage_service.api.workspace_usage import workspace_usage_router
from usage_service.application.check_system_health import CheckSystemHealth
from usage_service.application.list_key_usage import ListKeyUsage
from usage_service.application.list_requests import ListRequests
from usage_service.application.list_trial_usage import ListTrialUsage
from usage_service.application.list_workspace_usage import ListWorkspaceUsage
from usage_service.application.measure_performance import MeasurePerformance
from usage_service.application.summarize_usage import SummarizeUsage
from usage_service.config import UsageApiSettings


def create_app(settings: UsageApiSettings) -> FastAPI:
    """Uygulamayı verilen ayarlarla kurar. Veritabanına ilk istekte bağlanır."""
    engine = create_engine(settings.database_url.get_secret_value())
    keycloak = ServiceClient("keycloak", str(settings.keycloak_url))
    probes = HttpSystemProbes(_probe_urls(settings))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await keycloak.aclose()
        await probes.aclose()
        await engine.dispose()

    app = FastAPI(title="usage", lifespan=lifespan)
    app.include_router(health_router)
    app.include_router(ready_router(engine))
    app.include_router(status_router(engine))
    app.include_router(usage_reports_router(SummarizeUsage(SqlUsageReports(engine))))
    app.include_router(usage_requests_router(ListRequests(SqlUsageRequests(engine))))
    app.include_router(trial_usage_router(ListTrialUsage(SqlTrialReports(engine))))
    app.include_router(key_usage_router(ListKeyUsage(SqlKeyReports(engine))))
    app.include_router(performance_router(MeasurePerformance(SqlPerformanceReports(engine))))
    app.include_router(workspace_usage_router(ListWorkspaceUsage(SqlWorkspaceReports(engine))))
    app.include_router(system_health_router(CheckSystemHealth(probes)))
    add_problem_handlers(app)
    add_auth(app, TokenVerifier(keycloak, issuer=settings.keycloak_issuer))
    return app


def _probe_urls(settings: UsageApiSettings) -> ProbeUrls:
    return ProbeUrls(
        services={
            "account": str(settings.account_url),
            "chat": str(settings.chat_url),
            "model": str(settings.model_url),
            "billing": str(settings.billing_url),
            "usage": str(settings.usage_url),
            "media-jobs": str(settings.media_jobs_url),
        },
        rabbitmq=str(settings.rabbitmq_metrics_url),
        litellm=str(settings.litellm_url),
        keycloak=str(settings.keycloak_health_url),
    )


def app_from_env() -> FastAPI:
    """uvicorn'un çağırdığı fonksiyon (--factory): ayarları ortamdan okur, log ve izlemeyi kurar."""
    settings = UsageApiSettings()
    configure_logging(service="usage", level=settings.log_level)
    app = create_app(settings)
    configure_telemetry(app, service="usage", settings=settings)
    return app
