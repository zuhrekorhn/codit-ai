"""Bütün servislerin uygulamaları, yalnızca kökteki testler için.

Ayarlar uydurma. Hiçbir adreste bir şey çalışmaz, bu yüzden veritabanına ya da başka bir servise
giden istek hata verir.
"""

from collections.abc import Callable

from account_service.config import AccountApiSettings
from account_service.main import create_app as create_account_app
from billing_service.config import BillingApiSettings
from billing_service.main import create_app as create_billing_app
from chat_service.config import ChatApiSettings
from chat_service.main import create_app as create_chat_app
from fastapi import FastAPI
from media_jobs_service.config import MediaJobsApiSettings
from media_jobs_service.main import create_app as create_media_jobs_app
from model_service.config import ModelApiSettings
from model_service.main import create_app as create_model_app
from usage_service.config import UsageApiSettings
from usage_service.main import create_app as create_usage_app


def _account_app() -> FastAPI:
    return create_account_app(
        AccountApiSettings.model_validate(
            {
                "ACCOUNT_DATABASE_URL": "postgresql+psycopg://yok@127.0.0.1/yok",
                "KEYCLOAK_URL": "http://127.0.0.1:1",
                "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
                "KEYCLOAK_ACCOUNT_CLIENT_SECRET": "yok",
                "REQUIRED_CONSENTS": "terms:v1,privacy_notice:v1",
                "OPTIONAL_CONSENTS": "marketing:v1",
                # Hiçbir şeyi korumayan, herkesin bildiği anahtarlar.
                "TRIAL_SIGNING_KEYS": "tk1=" + "A" * 42 + "E=",
                "TRIAL_HASH_KEY": "test-" * 8,
                "TURNSTILE_SECRET_KEY": "yok",
            }
        )
    )


def _chat_app() -> FastAPI:
    return create_chat_app(
        ChatApiSettings.model_validate(
            {
                "CHAT_DATABASE_URL": "postgresql+psycopg://yok@127.0.0.1/yok",
                # Hiçbir veriyi korumayan, sıfırlardan oluşan bir anahtar.
                "CHAT_MASTER_KEYS": "mk1=" + "A" * 43 + "=",
                "CHAT_REDIS_URL": "redis://127.0.0.1:1",
                "KEYCLOAK_CHAT_CLIENT_SECRET": "yok",
                "MODEL_URL": "http://127.0.0.1:1",
                "ACCOUNT_URL": "http://127.0.0.1:1",
                "BILLING_URL": "http://127.0.0.1:1",
                "MEDIA_JOBS_URL": "http://127.0.0.1:1",
                "REQUIRED_CONSENTS": "terms:v1,privacy_notice:v1",
                "KEYCLOAK_URL": "http://127.0.0.1:1",
                "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
            }
        )
    )


def _model_app() -> FastAPI:
    return create_model_app(
        ModelApiSettings.model_validate(
            {
                "MODEL_DATABASE_URL": "postgresql+psycopg://yok@127.0.0.1/yok",
                "MODEL_REDIS_URL": "redis://127.0.0.1:1",
                "LITELLM_URL": "http://127.0.0.1:1",
                "LITELLM_MODEL_KEY": "yok",
                "LITELLM_PROVIDER_KEYS_KEY": "yok",
                "KEYCLOAK_URL": "http://127.0.0.1:1",
                "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
            }
        )
    )


def _usage_app() -> FastAPI:
    return create_usage_app(
        UsageApiSettings.model_validate(
            {
                "USAGE_DATABASE_URL": "postgresql+psycopg://yok@127.0.0.1/yok",
                "ACCOUNT_URL": "http://127.0.0.1:1",
                "CHAT_URL": "http://127.0.0.1:1",
                "MODEL_URL": "http://127.0.0.1:1",
                "BILLING_URL": "http://127.0.0.1:1",
                "USAGE_URL": "http://127.0.0.1:1",
                "MEDIA_JOBS_URL": "http://127.0.0.1:1",
                "LITELLM_URL": "http://127.0.0.1:1",
                "RABBITMQ_METRICS_URL": "http://127.0.0.1:1",
                "KEYCLOAK_HEALTH_URL": "http://127.0.0.1:1",
                "KEYCLOAK_URL": "http://127.0.0.1:1",
                "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
            }
        )
    )


def _billing_app() -> FastAPI:
    return create_billing_app(
        BillingApiSettings.model_validate(
            {
                "BILLING_DATABASE_URL": "postgresql+psycopg://yok@127.0.0.1/yok",
                "KEYCLOAK_URL": "http://127.0.0.1:1",
                "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
            }
        )
    )


def _media_jobs_app() -> FastAPI:
    return create_media_jobs_app(
        MediaJobsApiSettings.model_validate(
            {
                "MEDIA_JOBS_DATABASE_URL": "postgresql+psycopg://yok@127.0.0.1/yok",
                "KEYCLOAK_URL": "http://127.0.0.1:1",
                "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
                "KEYCLOAK_MEDIA_JOBS_CLIENT_SECRET": "yok",
                "MODEL_URL": "http://127.0.0.1:1",
                "BILLING_URL": "http://127.0.0.1:1",
                "MEDIA_JOBS_STORAGE_ENDPOINT": "http://127.0.0.1:1",
                "MEDIA_JOBS_STORAGE_ACCESS_KEY": "yok",
                "MEDIA_JOBS_STORAGE_SECRET_KEY": "yok",
                "REQUIRED_CONSENTS": "terms:v1",
                "MEDIA_JOBS_MASTER_KEYS": "mk1=" + "A" * 43 + "=",
                "LITELLM_URL": "http://litellm",
                "LITELLM_MEDIA_JOBS_KEY": "sk-yok",
            }
        )
    )


APPS: dict[str, Callable[[], FastAPI]] = {
    "account": _account_app,
    "billing": _billing_app,
    "chat": _chat_app,
    "media-jobs": _media_jobs_app,
    "model": _model_app,
    "usage": _usage_app,
}
