"""Alembic her komutta bu dosyayı çalıştırır."""

from codit_platform.migrations import run_migrations

from billing_service.adapters.tables import metadata
from billing_service.config import BillingSettings

run_migrations(metadata, BillingSettings().database_url.get_secret_value(), app_role="billing_app")
