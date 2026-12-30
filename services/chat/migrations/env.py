"""Alembic her komutta bu dosyayı çalıştırır."""

from codit_platform.migrations import run_migrations

from chat_service.adapters.tables import metadata
from chat_service.config import ChatSettings

run_migrations(metadata, ChatSettings().database_url.get_secret_value(), app_role="chat_app")
