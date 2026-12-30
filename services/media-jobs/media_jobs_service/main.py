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

from media_jobs_service.adapters.billing_quotes import BillingQuotes
from media_jobs_service.adapters.billing_reservations import BillingReservations
from media_jobs_service.adapters.file_cipher import AesFileCipher
from media_jobs_service.adapters.litellm_images import LiteLLMImages
from media_jobs_service.adapters.model_media_costs import ModelKeyFaults, ModelMediaCosts
from media_jobs_service.adapters.moderation import ModelModeration
from media_jobs_service.adapters.pillow_resizer import PillowResizer
from media_jobs_service.adapters.s3_file_store import S3FileStore, storage_client
from media_jobs_service.adapters.sql_job_results import SqlJobResults
from media_jobs_service.adapters.sql_jobs import SqlJobs
from media_jobs_service.adapters.sql_media_conversations import SqlMediaConversations
from media_jobs_service.adapters.sql_stored_files import SqlStoredFiles
from media_jobs_service.adapters.sql_upload_settings import SqlUploadSettings
from media_jobs_service.adapters.sql_uploads import SqlUploads
from media_jobs_service.adapters.storage_pool import StoragePool
from media_jobs_service.adapters.tables import audit_logs, outbox
from media_jobs_service.api.admin_uploads import admin_uploads_router
from media_jobs_service.api.estimates import estimates_router
from media_jobs_service.api.files import files_router
from media_jobs_service.api.internal_conversations import internal_conversations_router
from media_jobs_service.api.internal_files import internal_files_router
from media_jobs_service.api.internal_jobs import internal_jobs_router
from media_jobs_service.api.uploads import uploads_router
from media_jobs_service.application.cancel_job import CancelJob
from media_jobs_service.application.check_files import CheckFiles
from media_jobs_service.application.create_job import CreateJob, Limits
from media_jobs_service.application.estimate_media import EstimateMedia
from media_jobs_service.application.image_generation import GenerationParts, GeneratorLimits
from media_jobs_service.application.image_generators import ImageGenerators
from media_jobs_service.application.list_conversations import ListMediaConversations
from media_jobs_service.application.read_file import ReadFile
from media_jobs_service.application.read_job import ReadJob
from media_jobs_service.application.resize_file import ResizeFile
from media_jobs_service.application.start_job import StartJob
from media_jobs_service.application.upload_file import UploadFile
from media_jobs_service.config import MediaJobsApiSettings
from media_jobs_service.ports.image_provider import ImageProvider

# İşlem geçmişinin konuları (contracts/openapi/media-jobs.yaml).
AUDIT_TOPICS = {"settings": ("upload_settings.updated",)}

# Havuzda bağlantı en fazla bu kadar beklenir. createJob en geç ~25 sn'de dönmeli.
POOL_TIMEOUT_SECONDS = 5.0
# model'in tahmini bir okumadır, kısa sürede gelmeli. createJob'un son tarihi de keser.
MODEL_READ_SECONDS = 3.0
# Rezervini kaybeden işin iptali tekrarsız ve kısa sürede gider.
CANCEL_READ_SECONDS = 2.0
# Denetim 5 MB'a kadar görseli sağlayıcıya yollayıp cevabını bekliyor. model kendi çağrısını
# 3 saniyede kesiyor; buradaki süre ondan belirgin uzun olmalı, yoksa model kesintiyi kendisi
# bildirmeden önce biz bağlantıyı kapatır ve her yavaş çağrı kesinti sayılırdı.
MODERATION_READ_SECONDS = 8.0


def create_app(
    settings: MediaJobsApiSettings,
    *,
    transport: httpx2.AsyncBaseTransport | None = None,
    limits: Limits | None = None,
    provider: ImageProvider | None = None,
) -> FastAPI:
    """Uygulamayı verilen ayarlarla kurar. Veritabanına ilk istekte bağlanır.

    /ready yalnızca veritabanını yoklar, depo düşünce bütün uçlar kapanmasın diye depoya bakmaz.
    Ana anahtar ayarı okunamazsa servis açılmaz.
    transport, limits ve provider yalnızca testlerde verilir. transport Keycloak, model ve
    billing'in, provider görsel sağlayıcısının yerine geçer.
    """
    engine = create_engine(
        settings.database_url.get_secret_value(),
        max_connections=settings.db_max_connections,
        pool_timeout=POOL_TIMEOUT_SECONDS,
    )
    keycloak = ServiceClient("keycloak", str(settings.keycloak_url), transport=transport)
    token = ServiceTokenProvider(
        keycloak,
        client_id="media-jobs",
        client_secret=settings.keycloak_client_secret.get_secret_value(),
    )
    model = ServiceClient(
        "model",
        str(settings.model_url),
        auth=token,
        transport=transport,
        read_timeout=MODEL_READ_SECONDS,
    )
    # Denetimin istemcisi ayrı: hataları görsel üretiminin ve fiyat okumasının devresini açmamalı.
    moderation = ServiceClient(
        "model",
        str(settings.model_url),
        auth=token,
        transport=transport,
        read_timeout=MODERATION_READ_SECONDS,
    )
    billing = ServiceClient("billing", str(settings.billing_url), auth=token, transport=transport)
    # Kısa süre açık kalır, billing düzelince iptaller hemen gitsin.
    billing_cancels = ServiceClient(
        "billing",
        str(settings.billing_url),
        auth=token,
        transport=transport,
        read_timeout=CANCEL_READ_SECONDS,
        reset_timeout=1.0,
    )
    # Depoya ilk istekte bağlanılır.
    cipher = AesFileCipher(settings.master_keys)
    pool = StoragePool(downloads=settings.max_downloads)
    storage = storage_client(
        endpoint=settings.storage_endpoint,
        region=settings.storage_region,
        addressing_style=settings.storage_addressing_style,
        access_key=settings.storage_access_key.get_secret_value(),
        secret_key=settings.storage_secret_key.get_secret_value(),
    )
    resizer = PillowResizer()
    files = S3FileStore(storage, settings.storage_bucket, pool)
    jobs = SqlJobs(engine)
    costs = ModelMediaCosts(model)
    reservations = BillingReservations(billing, cancelling=billing_cancels)
    create_job = CreateJob(
        jobs,
        costs,
        reservations,
        limits or Limits(max_open_jobs=settings.max_open_jobs),
    )
    images = None
    if provider is None:
        images = provider = LiteLLMImages(
            str(settings.litellm_url), settings.litellm_key.get_secret_value()
        )
    generators = ImageGenerators(
        GenerationParts(
            provider,
            SqlJobResults(engine),
            files,
            cipher,
            ModelKeyFaults(model),
        ),
        GeneratorLimits(max_running=settings.max_running),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        # Görevler önce biter: kayıtları veritabanını, depoyu ve billing'i kullanıyor.
        await generators.shutdown()
        if images is not None:
            await images.aclose()
        pool.close()
        resizer.close()
        storage.close()
        await model.aclose()
        await moderation.aclose()
        await billing.aclose()
        await billing_cancels.aclose()
        await keycloak.aclose()
        await engine.dispose()

    app = FastAPI(title="media-jobs", lifespan=lifespan)
    app.include_router(health_router)
    app.include_router(ready_router(engine))
    app.include_router(status_router(engine, outbox=outbox))
    app.include_router(
        internal_jobs_router(
            create_job,
            ReadJob(jobs),
            CancelJob(jobs, reservations),
            StartJob(jobs, costs, reservations, generators),
        )
    )
    app.include_router(
        internal_conversations_router(ListMediaConversations(SqlMediaConversations(engine)))
    )
    app.include_router(
        estimates_router(
            EstimateMedia(costs, BillingQuotes(billing), now=lambda: datetime.now(UTC))
        )
    )
    uploads, upload_settings = SqlUploads(engine), SqlUploadSettings(engine)
    app.include_router(
        uploads_router(
            UploadFile(uploads, upload_settings, files, cipher, ModelModeration(moderation)),
            settings.required_consents,
        )
    )
    read_file = ReadFile(SqlStoredFiles(engine), files, cipher)
    app.include_router(files_router(read_file, ResizeFile(read_file, resizer)))
    app.include_router(internal_files_router(CheckFiles(uploads), read_file))
    app.include_router(admin_uploads_router(upload_settings))
    app.include_router(
        audit_logs_router(
            engine,
            audit_logs,
            "/v1/admin/media-jobs/audit-logs",
            topics=AUDIT_TOPICS,
            operation_id="adminListMediaJobsAuditLogs",
        )
    )
    add_problem_handlers(app)
    add_auth(app, TokenVerifier(keycloak, issuer=settings.keycloak_issuer))
    return app


def app_from_env() -> FastAPI:
    """uvicorn'un çağırdığı fonksiyon (--factory): ayarları ortamdan okur, log ve izlemeyi kurar."""
    settings = MediaJobsApiSettings()
    configure_logging(service="media-jobs", level=settings.log_level)
    app = create_app(settings)
    configure_telemetry(app, service="media-jobs", settings=settings)
    return app
