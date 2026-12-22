#!/bin/bash
# Her iş servisi için ayrı bir veritabanı ve o veritabanının sahibi olan ayrı bir kullanıcı açar.
# Bir servisin kullanıcısı başka bir servisin veritabanına bağlanamaz.
# PostgreSQL bu betiği yalnızca ilk açılışta, veri klasörü boşken çalıştırır.
set -euo pipefail

create_service_database() {
  local name="$1"
  local password="$2"

  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
    -v name="$name" -v password="$password" <<'SQL'
CREATE ROLE :"name" LOGIN PASSWORD :'password';
CREATE DATABASE :"name" OWNER :"name";
-- Varsayılan olarak her kullanıcı her veritabanına bağlanabilir. Bunu kapatıyorum,
-- veritabanına yalnızca sahibi (ve yönetici) bağlanabilsin.
REVOKE ALL ON DATABASE :"name" FROM PUBLIC;
SQL
}

create_service_database account "$ACCOUNT_DB_PASSWORD"
create_service_database chat "$CHAT_DB_PASSWORD"
create_service_database model "$MODEL_DB_PASSWORD"
create_service_database billing "$BILLING_DB_PASSWORD"
create_service_database usage "$USAGE_DB_PASSWORD"
# Veritabanı adlarında tire kullanılmaz, media-jobs servisinin veritabanı media_jobs.
create_service_database media_jobs "$MEDIA_JOBS_DB_PASSWORD"

# Keycloak bir iş servisi değil, ama verisini aynı kuralla kendi veritabanında tutar.
create_service_database keycloak "$KEYCLOAK_DB_PASSWORD"
# LiteLLM burada yalnızca sağlayıcı anahtarlarını şifreli tutar (ADR 0010).
create_service_database litellm "$LITELLM_DB_PASSWORD"
