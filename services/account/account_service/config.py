"""account servisinin ayarları."""

from typing import Annotated, Any

from codit_platform.config import KeycloakSettings, PlatformSettings
from pydantic import AnyHttpUrl, BeforeValidator, Field, SecretStr
from pydantic_settings import NoDecode

from account_service.domain.consent import ConsentDocument


def _split_documents(value: Any) -> Any:
    """Virgülle ayrılmış metni parçalar. Türün bilinip bilinmediğine pydantic bakar."""
    if not isinstance(value, str):
        return value
    documents = []
    for item in value.split(",") if value.strip() else []:
        consent_type, _, version = item.strip().partition(":")
        if not version:
            raise ValueError("expected type:version")
        documents.append({"consent_type": consent_type, "version": version})
    return documents


# NoDecode: pydantic-settings liste ayarlarını JSON sanıp çözmeye çalışmasın.
ConsentDocuments = Annotated[
    tuple[ConsentDocument, ...], NoDecode, BeforeValidator(_split_documents)
]


class AccountSettings(PlatformSettings):
    """Migration'ların ihtiyaç duyduğu ayarlar."""

    # .env dosyası bütün servislerin ortak dosyası. Bu yüzden ayarın adı
    # servisin adıyla başlıyor: ACCOUNT_DATABASE_URL.
    # SecretStr: adreste parola var, ayarlar yanlışlıkla log'a yazılsa da görünmez.
    database_url: SecretStr = Field(validation_alias="ACCOUNT_DATABASE_URL")


class _IdentitySettings(AccountSettings):
    """Keycloak'taki kullanıcı kayıtlarını değiştiren süreçlerin ortak ayarları."""

    keycloak_url: AnyHttpUrl
    # account-service istemcisinin sırrı. uid, wids ve consents bu istemciyle Keycloak'a
    # yazılır, silinen hesabın girişi de onunla kapatılır.
    keycloak_client_secret: SecretStr = Field(validation_alias="KEYCLOAK_ACCOUNT_CLIENT_SECRET")


class AccountApiSettings(_IdentitySettings, KeycloakSettings):
    """API'nin ayarları. Migration'ların Keycloak'a ihtiyacı yok."""

    # Sorulan onaylar ve metinlerin güncel sürümü, ör. terms:v1,privacy_notice:v1 (ADR 0013).
    # Varsayılan değer yok: unutulursa onay sessizce sorulmamış olmasın, servis açılmasın.
    required_consents: ConsentDocuments = Field(min_length=1, validation_alias="REQUIRED_CONSENTS")
    optional_consents: ConsentDocuments = Field(validation_alias="OPTIONAL_CONSENTS")


class AccountWorkerSettings(_IdentitySettings):
    """account-worker'ın ayarları. API'nin ve migration'ların RabbitMQ'ya ihtiyacı yok."""

    # Adresteki parola URL'e uygun yazılmalı (özel karakterler %xx olarak).
    rabbitmq_url: SecretStr = Field(validation_alias="RABBITMQ_URL")
