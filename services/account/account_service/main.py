"""Bağımlılıkları birbirine bağlar ve FastAPI uygulamasını kurar."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import httpx2
from codit_platform.audit_router import audit_logs_router
from codit_platform.auth import TokenVerifier, add_auth
from codit_platform.db import create_engine
from codit_platform.health import health_router
from codit_platform.http_client import ServiceClient, ServiceTokenProvider
from codit_platform.log import configure_logging
from codit_platform.problems import add_problem_handlers
from codit_platform.ready import ready_router
from codit_platform.status import status_router
from codit_platform.telemetry import configure_telemetry
from fastapi import FastAPI

from account_service.adapters.admin_audit import CHANGE_FAILED, SqlAdminAudit
from account_service.adapters.admin_lock import SqlAdminLock
from account_service.adapters.blocks import SqlUserBlocks
from account_service.adapters.consents import SqlConsentRepository
from account_service.adapters.deletions import SqlAccountDeletions
from account_service.adapters.keycloak import CLIENT_ID, KeycloakIdentityProvider
from account_service.adapters.profiles import SqlProfileRepository
from account_service.adapters.rejected_signups import SqlRejectedSignups
from account_service.adapters.report_downloads import REPORT_DOWNLOADED, SqlReportDownloads
from account_service.adapters.signup_settings import SqlSignupSettings
from account_service.adapters.tables import audit_logs, outbox
from account_service.adapters.trial_settings import SqlTrialSettings
from account_service.adapters.trial_tokens import SignedTrialTokens
from account_service.adapters.trials import SqlTrialSessions
from account_service.adapters.turnstile import TURNSTILE_URL, TurnstileBotCheck
from account_service.adapters.user_directory import KeycloakUserDirectory
from account_service.adapters.user_list import SqlUserList
from account_service.adapters.visitor_hash import HmacVisitorHasher
from account_service.api.admin_admins import AdminUseCases, admin_admins_router
from account_service.api.admin_blocks import admin_blocks_router
from account_service.api.admin_users import admin_users_router
from account_service.api.consents import consents_router
from account_service.api.me import me_router
from account_service.api.report_downloads import report_downloads_router
from account_service.api.signup_options import signup_options_router
from account_service.api.signup_settings import signup_settings_router
from account_service.api.trial_settings import trial_settings_router
from account_service.api.trials import trials_router
from account_service.application.add_admin import AddAdmin
from account_service.application.admin_changes import AdminChanges
from account_service.application.block_user import ApplyBlocks, BlockUser
from account_service.application.browse_users import BrowseUsers
from account_service.application.check_signup import CheckSignup
from account_service.application.consents import ImportSignupConsents, ListConsents, RecordConsents
from account_service.application.current_admins import CurrentAdmins
from account_service.application.delete_account import CloseIdentities, DeleteAccount
from account_service.application.get_profile import GetProfile
from account_service.application.list_admins import ListAdmins
from account_service.application.open_profile import OpenProfile
from account_service.application.open_trial import OpenTrial
from account_service.application.remove_admin import RemoveAdmin
from account_service.application.reset_admin_phone import ResetAdminPhone
from account_service.application.use_trial import UseTrialMessage
from account_service.config import AccountApiSettings
from account_service.domain.admin_change import AdminChange
from account_service.domain.consent import ConsentPolicy

# İşlem geçmişinin konuları (contracts/openapi/account.yaml).
AUDIT_TOPICS = {
    "users": ("user.blocked", "user.unblocked"),
    "admins": (*AdminChange, CHANGE_FAILED),
    "settings": ("trial_settings.updated", "signup_settings.updated"),
    "reports": (REPORT_DOWNLOADED,),
}


def _now() -> datetime:
    return datetime.now(UTC)


def create_app(
    settings: AccountApiSettings,
    *,
    keycloak_transport: httpx2.AsyncBaseTransport | None = None,
    turnstile_transport: httpx2.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Uygulamayı verilen ayarlarla kurar. Veritabanına ve Keycloak'a ilk istekte bağlanır.

    *_transport yalnızca testler içindir, Keycloak'ı ve Cloudflare'i taklit etmeyi sağlar.
    """
    engine = create_engine(settings.database_url.get_secret_value())
    keycloak_url = str(settings.keycloak_url)
    keycloak = ServiceClient("keycloak", keycloak_url, transport=keycloak_transport)
    token = ServiceTokenProvider(
        keycloak,
        client_id=CLIENT_ID,
        client_secret=settings.keycloak_client_secret.get_secret_value(),
    )
    keycloak_admin = ServiceClient(
        "keycloak", keycloak_url, auth=token, transport=keycloak_transport
    )

    directory = KeycloakUserDirectory(
        keycloak_url, settings.keycloak_client_secret.get_secret_value(), keycloak_transport
    )
    cloudflare = ServiceClient("turnstile", TURNSTILE_URL, transport=turnstile_transport)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await cloudflare.aclose()
        await directory.aclose()
        await keycloak_admin.aclose()
        await keycloak.aclose()
        await engine.dispose()

    app = FastAPI(title="account", lifespan=lifespan)
    profiles = SqlProfileRepository(engine)
    app.include_router(health_router)
    app.include_router(ready_router(engine))
    app.include_router(status_router(engine, outbox=outbox))
    identities = KeycloakIdentityProvider(keycloak_admin)
    get_profile = GetProfile(profiles)
    consents = SqlConsentRepository(engine)
    policy = ConsentPolicy(settings.required_consents, settings.optional_consents)
    list_consents = ListConsents(consents, policy)
    import_consents = ImportSignupConsents(consents, policy, identities)
    trial_sessions = SqlTrialSessions(engine)
    trial_tokens = SignedTrialTokens(settings.trial_signing_keys)
    signup_settings = SqlSignupSettings(engine)
    app.include_router(signup_settings_router(signup_settings))
    open_profile = OpenProfile(
        profiles,
        identities,
        import_consents,
        trial_sessions,
        trial_tokens,
        CheckSignup(signup_settings, identities, SqlRejectedSignups(engine)),
    )
    deletions = SqlAccountDeletions(engine)
    user_list = SqlUserList(engine)
    current_admins = CurrentAdmins(directory, user_list)
    admin_lock = SqlAdminLock(engine)
    delete_account = DeleteAccount(
        profiles,
        deletions,
        CloseIdentities(deletions, identities),
        current_admins,
        admin_lock,
    )
    app.include_router(me_router(open_profile, get_profile, list_consents, delete_account))
    app.include_router(
        consents_router(get_profile, list_consents, RecordConsents(consents, policy, identities))
    )
    app.include_router(admin_users_router(BrowseUsers(user_list, directory)))
    admin_changes = AdminChanges(current_admins, admin_lock, SqlAdminAudit(engine))
    admin_use_cases = AdminUseCases(
        list_admins=ListAdmins(directory, user_list),
        add=AddAdmin(directory, user_list, identities, admin_changes),
        remove=RemoveAdmin(user_list, identities, admin_changes),
        reset_phone=ResetAdminPhone(user_list, identities, admin_changes),
    )
    app.include_router(admin_admins_router(admin_use_cases))
    blocks = SqlUserBlocks(engine)
    block_user = BlockUser(blocks, ApplyBlocks(blocks, identities), current_admins)
    app.include_router(admin_blocks_router(block_user))
    app.include_router(
        audit_logs_router(
            engine,
            audit_logs,
            "/v1/admin/account/audit-logs",
            topics=AUDIT_TOPICS,
            operation_id="adminListAccountAuditLogs",
        )
    )
    trial_settings = SqlTrialSettings(engine)
    app.include_router(report_downloads_router(SqlReportDownloads(engine)))
    app.include_router(trial_settings_router(trial_settings))
    app.include_router(signup_options_router(trial_settings, signup_settings))
    open_trial = OpenTrial(
        trial_sessions,
        trial_tokens,
        HmacVisitorHasher(settings.trial_hash_key),
        TurnstileBotCheck(cloudflare, settings.turnstile_secret_key),
        settings=trial_settings,
        clock=_now,
    )
    use_message = UseTrialMessage(trial_sessions, settings=trial_settings, clock=_now)
    app.include_router(
        trials_router(open_trial, use_message, trial_sessions, trial_tokens.public_keys())
    )
    add_problem_handlers(app)
    add_auth(app, TokenVerifier(keycloak, issuer=settings.keycloak_issuer))
    return app


def app_from_env() -> FastAPI:
    """uvicorn'un çağırdığı fonksiyon (--factory): ayarları ortamdan okur, log ve izlemeyi kurar."""
    settings = AccountApiSettings()
    configure_logging(service="account", level=settings.log_level)
    app = create_app(settings)
    configure_telemetry(app, service="account", settings=settings)
    return app
