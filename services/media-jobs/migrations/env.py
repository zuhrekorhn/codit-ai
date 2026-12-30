"""Alembic her komutta bu dosyayı çalıştırır."""

from codit_platform.migrations import run_migrations

from media_jobs_service.adapters.tables import metadata
from media_jobs_service.config import MediaJobsSettings

run_migrations(
    metadata, MediaJobsSettings().database_url.get_secret_value(), app_role="media_jobs_app"
)
