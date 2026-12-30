"""Alembic her komutta bu dosyayı çalıştırır."""

from codit_platform.migrations import run_migrations

from model_service.adapters.tables import metadata
from model_service.config import ModelSettings

run_migrations(metadata, ModelSettings().database_url.get_secret_value(), app_role="model_app")
