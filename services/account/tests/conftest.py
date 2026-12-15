"""account testlerinin ortak fixture'ları."""

import pytest

from account_service.config import AccountApiSettings


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> AccountApiSettings:
    """Hiçbir yere bağlanmayan ayarlar. .env okunmaz, test CI'dakiyle aynı koşulda çalışır."""
    monkeypatch.setenv("ACCOUNT_DATABASE_URL", "postgresql+psycopg://yok@127.0.0.1:1/yok")
    monkeypatch.setenv("KEYCLOAK_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("KEYCLOAK_ISSUER", "http://127.0.0.1:1/realms/codit")
    monkeypatch.setenv("KEYCLOAK_ACCOUNT_CLIENT_SECRET", "yok")
    monkeypatch.setenv("REQUIRED_CONSENTS", "terms:v1,privacy_notice:v1")
    monkeypatch.setenv("OPTIONAL_CONSENTS", "product_improvement:v1,marketing:v1")
    # Hiçbir şeyi korumayan, herkesin bildiği anahtarlar.
    monkeypatch.setenv("TRIAL_SIGNING_KEYS", "tk1=" + "A" * 42 + "E=")
    monkeypatch.setenv("TRIAL_HASH_KEY", "test-" * 8)
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "yok")
    return AccountApiSettings(_env_file=None)
