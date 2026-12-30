"""Alembic her komutta bu dosyayı çalıştırır."""

from codit_platform.migrations import run_migrations

from account_service.adapters.tables import metadata
from account_service.config import AccountSettings

run_migrations(metadata, AccountSettings().database_url.get_secret_value(), app_role="account_app")
