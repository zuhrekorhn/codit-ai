"""Bağımlılıkları birbirine bağlar ve FastAPI uygulamasını kurar."""

import asyncio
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

from chat_service.adapters.account_trials import (
    AccountTrialAllowance,
    AccountTrialOwners,
    SignedTrialTokens,
)
from chat_service.adapters.answer_limit import RedisAnswerLimit
from chat_service.adapters.answers import SqlAnswerRepository
from chat_service.adapters.billing_credits import BillingCredits
from chat_service.adapters.conversation_claims import SqlConversationClaims
from chat_service.adapters.conversation_summaries import SqlConversationSummaries
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.env_master_key import EnvMasterKey
from chat_service.adapters.guest_settings import SqlGuestSettings
from chat_service.adapters.media_jobs_files import HttpAttachedFiles
from chat_service.adapters.media_jobs_images import HttpImageJobs
from chat_service.adapters.message_ratings import SqlMessageRatings
from chat_service.adapters.message_reports import SqlMessageReports
from chat_service.adapters.message_router import HttpMessageRouter
from chat_service.adapters.message_search import SqlSearchableMessages
from chat_service.adapters.messages import SqlMessageReader
from chat_service.adapters.model_service import HttpModelService
from chat_service.adapters.moderation import ModelModeration
from chat_service.adapters.saved_conversations import SqlSavedConversations
from chat_service.adapters.search_limit import message_search_limit, title_search_limit
from chat_service.adapters.summarizer import READ_SECONDS, HttpSummarizer
from chat_service.adapters.tables import audit_logs, outbox
from chat_service.api.admin_reports import admin_reports_router
from chat_service.api.answer_streams import add_answer_handlers
from chat_service.api.answers import answers_router
from chat_service.api.context import context_router
from chat_service.api.conversations import conversations_router
from chat_service.api.images import images_router
from chat_service.api.limits import limits_router
from chat_service.api.message_search import message_search_router
from chat_service.api.messages import messages_router
from chat_service.api.trial import (
    GuestAccess,
    claim_router,
    trial_answers_router,
    trial_messages_router,
)
from chat_service.application.answer_producer import AnswerProducers, ProducerLimits
from chat_service.application.browse_reports import BrowseReports
from chat_service.application.cancel_answer import CancelAnswer
from chat_service.application.claim_conversations import ClaimConversations
from chat_service.application.conversation_context import ConversationContext
from chat_service.application.load_images import LoadImages
from chat_service.application.manage_conversations import ManageConversations
from chat_service.application.prepare_summaries import PrepareSummaries
from chat_service.application.rate_answer import RateAnswer
from chat_service.application.read_messages import ReadMessages
from chat_service.application.report_answer import ReportAnswer
from chat_service.application.resize_image import ResizeImage
from chat_service.application.search_messages import SearchMessages
from chat_service.application.send_image import SendImage
from chat_service.application.send_message import ANSWER_DEADLINE, SendMessage
from chat_service.application.summarized_history import SummarizedHistory
from chat_service.config import ChatApiSettings

# media-jobs'un createJob ucu en geç ~25 saniyede döner, okuma süresi ondan biraz uzun.
MEDIA_JOBS_READ_SECONDS = 30.0

# İşlem geçmişinin konuları (contracts/openapi/chat.yaml).
AUDIT_TOPICS = {"reports": ("report.reviewed",), "settings": ("guest_settings.updated",)}


def create_app(
    settings: ChatApiSettings,
    *,
    transport: httpx2.AsyncBaseTransport | None = None,
    limits: ProducerLimits | None = None,
) -> FastAPI:
    """Uygulamayı verilen ayarlarla kurar.

    Açılırken veritabanına bağlanır: şifreleme anahtarları açılamazsa servis de açılmaz.
    transport ve limits yalnızca testlerde verilir. transport, Keycloak ile model'in yerine geçer.
    """
    engine = create_engine(
        settings.database_url.get_secret_value(), max_connections=settings.db_max_connections
    )
    cipher = DataKeyCipher(engine, EnvMasterKey(settings.master_keys))
    keycloak = ServiceClient("keycloak", str(settings.keycloak_url), transport=transport)
    token = ServiceTokenProvider(
        keycloak,
        client_id="chat",
        client_secret=settings.keycloak_client_secret.get_secret_value(),
    )
    model = ServiceClient("model", str(settings.model_url), auth=token, transport=transport)
    account = ServiceClient("account", str(settings.account_url), auth=token, transport=transport)
    billing = ServiceClient("billing", str(settings.billing_url), auth=token, transport=transport)
    # Kısa süre açık kalır, billing düzelince iptaller hemen gitsin.
    billing_cancels = ServiceClient(
        "billing", str(settings.billing_url), auth=token, transport=transport, reset_timeout=1.0
    )
    credits_ = BillingCredits(
        billing,
        cancelling=billing_cancels,
        max_answer_seconds=int(ANSWER_DEADLINE.total_seconds()),
    )
    # Kısa süre açık kalır: model yeniden açılınca harcama hemen sorulabilsin.
    model_spending = ServiceClient(
        "model", str(settings.model_url), auth=token, transport=transport, reset_timeout=1.0
    )
    model_service = HttpModelService(model, spending=model_spending)
    # Görsel isteği kontrolü cevap vermezse sohbet sürer, bu yüzden devresi ayrıdır.
    message_router = ServiceClient(
        "model", str(settings.model_url), auth=token, transport=transport
    )
    # İçerik denetimi cevap vermezse metin geçiyor, bu yüzden devresi ayrı. Zaman aşımı kısa:
    # çağrı ücretsiz, gerçek bedeli kullanıcının beklemesi (services/model/README.md).
    moderation = ServiceClient(
        "model", str(settings.model_url), auth=token, transport=transport, read_timeout=3.0
    )
    summarizer = ServiceClient(
        "model",
        str(settings.model_url),
        auth=token,
        transport=transport,
        read_timeout=READ_SECONDS,
    )
    # createJob 25 saniyeye kadar sürebilir (media-jobs.yaml).
    media_jobs = ServiceClient(
        "media-jobs",
        str(settings.media_jobs_url),
        auth=token,
        transport=transport,
        read_timeout=MEDIA_JOBS_READ_SECONDS,
    )
    answers = SqlAnswerRepository(engine, cipher)
    limits = limits or ProducerLimits(max_answers=settings.max_answers)
    # Okunamayan görseller görsel oluşturan istemcinin devresini açmasın diye ayrıdır.
    media_files = ServiceClient(
        "media-jobs", str(settings.media_jobs_url), auth=token, transport=transport
    )
    attached_files = HttpAttachedFiles(media_files)
    producers = AnswerProducers(model_service, answers, LoadImages(attached_files), limits)
    search_limit = title_search_limit(settings.redis_url.get_secret_value())
    message_searches = message_search_limit(settings.redis_url.get_secret_value())
    answer_limit = RedisAnswerLimit(
        settings.redis_url.get_secret_value(), answers_per_minute=settings.answers_per_minute
    )
    read = ReadMessages(SqlMessageReader(engine, cipher))
    summaries = SqlConversationSummaries(engine, cipher)
    preparing = PrepareSummaries(summaries, HttpSummarizer(summarizer), credits_)
    guests = SqlGuestSettings(engine)
    send = SendMessage(
        SqlConversationRepository(engine, cipher),
        read,
        model_service,
        HttpMessageRouter(message_router),
        credits_,
        AccountTrialAllowance(account),
        answer_limit,
        producers,
        SummarizedHistory(summaries, preparing, enabled=settings.summaries),
        attached_files,
        ModelModeration(moderation),
        guests,
        clock=lambda: datetime.now(UTC),
    )

    send_image = SendImage(
        SqlConversationRepository(engine, cipher), read, HttpImageJobs(media_jobs), answer_limit
    )
    resize_image = ResizeImage(SqlConversationRepository(engine, cipher), answer_limit)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            await cipher.load()
            yield
        finally:
            # Akan cevaplar model'e ve veritabanına ihtiyaç duyar, önce onlar biter (ADR 0011).
            # İptaller onlarla aynı anda beklenir, kapanış süresi uzamaz.
            await asyncio.gather(producers.shutdown(), preparing.shutdown(), credits_.aclose())
            await answer_limit.aclose()
            await search_limit.aclose()
            await message_searches.aclose()
            await model.aclose()
            await model_spending.aclose()
            await message_router.aclose()
            await moderation.aclose()
            await summarizer.aclose()
            await account.aclose()
            await billing.aclose()
            await billing_cancels.aclose()
            await media_jobs.aclose()
            await media_files.aclose()
            await keycloak.aclose()
            await engine.dispose()

    app = FastAPI(title="chat", lifespan=lifespan)
    app.include_router(health_router)
    app.include_router(ready_router(engine, redis_url=settings.redis_url.get_secret_value()))
    app.include_router(
        status_router(engine, redis_url=settings.redis_url.get_secret_value(), outbox=outbox)
    )
    manage = ManageConversations(SqlSavedConversations(engine, cipher), model_service, search_limit)
    cancel = CancelAnswer(answers, model_service, read)
    app.include_router(conversations_router(manage))
    context = ConversationContext(
        SqlConversationRepository(engine, cipher),
        read,
        summaries,
        preparing,
        credits_,
        answer_limit,
        enabled=settings.summaries,
    )
    app.include_router(context_router(context, settings.required_consents))
    rate = RateAnswer(read, SqlMessageRatings(engine))
    reports = SqlMessageReports(engine, cipher)
    report = ReportAnswer(read, reports)
    app.include_router(messages_router(read, cancel, rate, report))
    search = SearchMessages(SqlSearchableMessages(engine, cipher), message_searches)
    app.include_router(message_search_router(search))
    app.include_router(
        answers_router(send, send_image, resize_image, read, settings.required_consents)
    )
    app.include_router(images_router(send_image, resize_image, read, settings.required_consents))
    guest = GuestAccess(SignedTrialTokens(account))
    app.include_router(trial_answers_router(send, read, guest))
    app.include_router(trial_messages_router(read, cancel, manage, guest))
    claim = ClaimConversations(AccountTrialOwners(account), SqlConversationClaims(engine))
    app.include_router(claim_router(claim, guest))
    app.include_router(limits_router(settings.answers_per_minute, guests))
    app.include_router(admin_reports_router(BrowseReports(reports)))
    app.include_router(
        audit_logs_router(
            engine,
            audit_logs,
            "/v1/admin/chat/audit-logs",
            topics=AUDIT_TOPICS,
            operation_id="adminListChatAuditLogs",
        )
    )
    add_problem_handlers(app)
    add_answer_handlers(app)
    add_auth(app, TokenVerifier(keycloak, issuer=settings.keycloak_issuer))
    return app


def app_from_env() -> FastAPI:
    """uvicorn'un çağırdığı fonksiyon (--factory): ayarları ortamdan okur, log ve izlemeyi kurar."""
    settings = ChatApiSettings()
    configure_logging(service="chat", level=settings.log_level)
    app = create_app(settings)
    configure_telemetry(app, service="chat", settings=settings)
    return app
