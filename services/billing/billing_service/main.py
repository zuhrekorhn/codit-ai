"""Bağımlılıkları birbirine bağlar ve FastAPI uygulamasını kurar."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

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

from billing_service.adapters.audit_topics import AUDIT_TOPICS
from billing_service.adapters.credit_ledger import SqlCreditLedger
from billing_service.adapters.credit_rate import SqlCreditRateSettings
from billing_service.adapters.managed_credits import SqlManagedCredits
from billing_service.adapters.offers import SqlOffers
from billing_service.adapters.reservations import SqlReservations
from billing_service.adapters.spending_controls import SqlSpendingControls
from billing_service.adapters.tables import audit_logs, credit_packs, plans
from billing_service.adapters.welcome_credit import SqlWelcomeCreditSettings
from billing_service.api.admin_credit_grants import admin_credit_grants_router
from billing_service.api.admin_credit_packs import admin_credit_packs_router
from billing_service.api.admin_credit_rate import admin_credit_rate_router
from billing_service.api.admin_plans import admin_plans_router
from billing_service.api.admin_spending_limits import admin_spending_limits_router
from billing_service.api.admin_welcome_credit import admin_welcome_credit_router
from billing_service.api.credits import admin_credits_router, credits_router
from billing_service.api.quotes import quotes_router
from billing_service.api.reservations import reservations_router
from billing_service.api.todays_limits import todays_limits_router
from billing_service.application.manage_credit_rate import ManageCreditRate
from billing_service.application.manage_credits import ManageCredits
from billing_service.application.manage_offers import ManageOffers
from billing_service.application.manage_spending import ManageSpending
from billing_service.application.manage_welcome_credit import ManageWelcomeCredit
from billing_service.application.reserve_credit import ReserveCredit
from billing_service.application.view_credits import ViewCredits
from billing_service.config import BillingApiSettings


def create_app(settings: BillingApiSettings) -> FastAPI:
    """Uygulamayı verilen ayarlarla kurar. Veritabanına ilk istekte bağlanır."""
    engine = create_engine(settings.database_url.get_secret_value())
    keycloak = ServiceClient("keycloak", str(settings.keycloak_url))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await keycloak.aclose()
        await engine.dispose()

    app = FastAPI(title="billing", lifespan=lifespan)
    app.include_router(health_router)
    app.include_router(ready_router(engine))
    app.include_router(status_router(engine))
    credit_rate = SqlCreditRateSettings(engine)
    view_credits = ViewCredits(SqlCreditLedger(engine), credit_rate)
    app.include_router(credits_router(view_credits))
    app.include_router(admin_credits_router(view_credits))
    app.include_router(reservations_router(ReserveCredit(SqlReservations(engine))))
    app.include_router(quotes_router())
    app.include_router(admin_credit_grants_router(ManageCredits(SqlManagedCredits(engine))))
    manage_spending = ManageSpending(SqlSpendingControls(engine))
    app.include_router(admin_spending_limits_router(manage_spending))
    app.include_router(todays_limits_router(manage_spending))
    welcome_credit = ManageWelcomeCredit(SqlWelcomeCreditSettings(engine))
    app.include_router(admin_welcome_credit_router(welcome_credit))
    app.include_router(admin_credit_rate_router(ManageCreditRate(credit_rate)))
    app.include_router(admin_plans_router(ManageOffers(SqlOffers(engine, plans))))
    app.include_router(admin_credit_packs_router(ManageOffers(SqlOffers(engine, credit_packs))))
    app.include_router(
        audit_logs_router(
            engine,
            audit_logs,
            "/v1/admin/billing/audit-logs",
            topics=AUDIT_TOPICS,
            operation_id="adminListBillingAuditLogs",
        )
    )
    add_problem_handlers(app)
    add_auth(app, TokenVerifier(keycloak, issuer=settings.keycloak_issuer))
    return app


def app_from_env() -> FastAPI:
    """uvicorn'un çağırdığı fonksiyon (--factory): ayarları ortamdan okur, log ve izlemeyi kurar."""
    settings = BillingApiSettings()
    configure_logging(service="billing", level=settings.log_level)
    app = create_app(settings)
    configure_telemetry(app, service="billing", settings=settings)
    return app
