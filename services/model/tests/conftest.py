"""model testlerinin ortak fixture'ları."""

import pytest

from model_service.config import ModelApiSettings


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> ModelApiSettings:
    """Hiçbir yere bağlanmayan ayarlar. .env okunmaz, test CI'dakiyle aynı koşulda çalışır."""
    monkeypatch.setenv("MODEL_DATABASE_URL", "postgresql+psycopg://yok@127.0.0.1:1/yok")
    monkeypatch.setenv("KEYCLOAK_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("KEYCLOAK_ISSUER", "http://127.0.0.1:1/realms/codit")
    monkeypatch.setenv("LITELLM_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("LITELLM_MASTER_KEY", "yok")
    monkeypatch.setenv("MODEL_REDIS_URL", "redis://127.0.0.1:1")
    return ModelApiSettings(_env_file=None)
