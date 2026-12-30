"""Alembic her komutta bu dosyayı çalıştırır."""

from codit_platform.migrations import run_migrations

from usage_service.adapters.tables import metadata
from usage_service.config import UsageSettings

run_migrations(metadata, UsageSettings().database_url.get_secret_value(), app_role="usage_app")
