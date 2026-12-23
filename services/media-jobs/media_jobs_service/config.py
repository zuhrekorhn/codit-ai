"""media-jobs servisinin ayarları."""

from typing import Annotated, Any, Literal

from codit_platform.config import KeycloakSettings, PlatformSettings
from pydantic import AnyHttpUrl, BeforeValidator, Field, SecretStr, StringConstraints
from pydantic_settings import NoDecode


def _split(value: Any) -> Any:
    return [item.strip() for item in value.split(",")] if isinstance(value, str) else value


# Bir onay metni ve sürümü, ör. terms:v1.
ConsentVersion = Annotated[str, StringConstraints(pattern=r"^[a-z_]+:\w+$")]


class MediaJobsSettings(PlatformSettings):
    """Migration'ların ihtiyaç duyduğu ayar. API ve worker kendi ayarlarını buna ekler."""

    # .env dosyası bütün servislerin ortak dosyası. Bu yüzden ayarın adı
    # servisin adıyla başlıyor: MEDIA_JOBS_DATABASE_URL.
    # SecretStr: adreste parola var, ayarlar yanlışlıkla log'a yazılsa da görünmez.
    database_url: SecretStr = Field(validation_alias="MEDIA_JOBS_DATABASE_URL")


class StorageSettings(PlatformSettings):
    """Dosya deposu (ADR 0016). API ve worker ikisi de kullanır."""

    # S3 uyumlu depo. Yerelde SeaweedFS, adres compose'da verilir.
    storage_endpoint: str = Field(validation_alias="MEDIA_JOBS_STORAGE_ENDPOINT")
    storage_bucket: str = Field(default="media-files", validation_alias="MEDIA_JOBS_STORAGE_BUCKET")
    # Bölge imzaya girer, yanlışsa her istek reddedilir. Hetzner fsn1, R2 auto bekliyor.
    storage_region: str = Field(default="us-east-1", validation_alias="MEDIA_JOBS_STORAGE_REGION")
    # Yerelde path. AWS yeni özelliklerini yalnızca virtual adresle veriyor.
    storage_addressing_style: Literal["path", "virtual"] = Field(
        default="path", validation_alias="MEDIA_JOBS_STORAGE_ADDRESSING_STYLE"
    )
    storage_access_key: SecretStr = Field(validation_alias="MEDIA_JOBS_STORAGE_ACCESS_KEY")
    storage_secret_key: SecretStr = Field(validation_alias="MEDIA_JOBS_STORAGE_SECRET_KEY")


class MediaJobsApiSettings(MediaJobsSettings, KeycloakSettings, StorageSettings):
    """API'nin ayarları. Kullanıcının ve chat'in token'ı Keycloak'ın anahtarlarıyla doğrulanır."""

    # media-jobs'un servis token'ını almak için kullandığı sır.
    keycloak_client_secret: SecretStr = Field(validation_alias="KEYCLOAK_MEDIA_JOBS_CLIENT_SECRET")
    # Görsellerin anahtarlarını kilitleyen ana anahtarlar. Biçimi adapters/file_cipher.py'de.
    # Worker görselleri açmaz, yalnızca siler. Bu yüzden ana anahtar yalnızca API'de.
    master_keys: SecretStr = Field(validation_alias="MEDIA_JOBS_MASTER_KEYS")
    # Görselin modeli ve fiyat kopyası buradan alınır.
    model_url: AnyHttpUrl
    # İş açılırken yer ayrılan servis. Cevap vermezse iş reserved olmaz.
    billing_url: AnyHttpUrl
    # Bütün kopyalarda aynı anda açık en fazla iş (reserving, reserved, running). Sınır
    # kapasite içindir, parayı billing'in freni sınırlar. Fazlası 503 alır.
    max_open_jobs: int = Field(default=50, gt=0, validation_alias="MEDIA_JOBS_MAX_OPEN_JOBS")
    # Bu sürecin veritabanına açacağı en fazla bağlantı. Worker kendi havuzunu açar.
    db_max_connections: int = Field(
        default=10, gt=0, validation_alias="MEDIA_JOBS_DB_MAX_CONNECTIONS"
    )
    # Aynı anda en fazla bu kadar dosya indirilir, fazlası 2 sn bekler, sonra 503 alır. Depo
    # çağrılarının toplamı 16, kalanı görsel kaydına ve silmeye ayrılır (adapters/storage_pool.py).
    # Her indirme şifreli ve açık bayt için dosyanın iki katı kadar bellek tutar.
    max_downloads: int = Field(default=12, gt=0, lt=16, validation_alias="MEDIA_JOBS_MAX_DOWNLOADS")
    # Görseller LiteLLM'den istenir (adapters/litellm_images.py). Anahtar yalnızca
    # görsel ucuna ulaşabilir (ADR 0010, "Servislerin anahtarları"). Yerelde LiteLLM'in sahte
    # modelleri cevap verir, hangisinin kullanılacağını görsel kuralı seçer.
    litellm_url: AnyHttpUrl
    litellm_key: SecretStr = Field(validation_alias="LITELLM_MEDIA_JOBS_KEY")
    # Görsel yüklemek için token'da bulunması gereken onaylar. account ve chat ile aynı değeri okur
    # (ADR 0013). Varsayılanı yok: unutulursa servis açılmasın.
    # NoDecode: pydantic-settings listeyi JSON sanıp çözmeye çalışmasın.
    required_consents: Annotated[frozenset[ConsentVersion], NoDecode, BeforeValidator(_split)] = (
        Field(min_length=1, validation_alias="REQUIRED_CONSENTS")
    )
    # Bu süreçte aynı anda üretilen en fazla görsel. Fazlası 503 alır, chat başka kopyayı dener.
    max_running: int = Field(default=10, gt=0, validation_alias="MEDIA_JOBS_MAX_RUNNING")


class MediaJobsWorkerSettings(MediaJobsSettings, StorageSettings):
    """media-jobs-worker'ın ayarları: olayları gönderir, yarıda kalan işleri süpürür, eski
    kayıtları siler. Görselleri açmaz, bu yüzden ana anahtarı yoktur."""

    # Adresteki parola URL'e uygun yazılmalı (özel karakterler %xx olarak).
    rabbitmq_url: SecretStr = Field(validation_alias="RABBITMQ_URL")
    # Süpürülen işin rezervi billing'den media-jobs'un servis token'ıyla iptal edilir.
    keycloak_url: AnyHttpUrl
    keycloak_client_secret: SecretStr = Field(validation_alias="KEYCLOAK_MEDIA_JOBS_CLIENT_SECRET")
    billing_url: AnyHttpUrl
    # Kapalıyken günlük kontrol kaydı olmayan nesneleri yalnızca sayar (ADR 0016). Dışarıdan
    # kullanıcı almadan önce sayılara bakıp açacağım.
    delete_orphans: bool = Field(default=False, validation_alias="MEDIA_JOBS_DELETE_ORPHANS")
    # Relay, süpürmeler ve temizlik aynı havuzu kullanır.
    db_max_connections: int = Field(
        default=5, gt=0, validation_alias="MEDIA_JOBS_WORKER_DB_MAX_CONNECTIONS"
    )
