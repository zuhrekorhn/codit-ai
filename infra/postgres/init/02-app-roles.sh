#!/bin/bash
# Her iş servisi için az yetkili ikinci bir kullanıcı açar (ör. chat_app, ADR 0008).
# Tabloların sahibi 01-service-databases.sh'in açtığı kullanıcıdır, onu yalnızca migration'lar
# kullanır. Tablolardaki izinleri bu betik değil, migrate adımı verir.
# PostgreSQL bu betiği ilk açılışta kendisi çalıştırır. Dolu bir veritabanında elle çalıştırılır:
#   docker compose exec postgres bash /docker-entrypoint-initdb.d/02-app-roles.sh
# Tekrar çalıştırmak zararsızdır, parolaları .env'deki değerlere getirir.
set -euo pipefail

create_app_role() {
  local database="$1"
  local password="$2"

  # Elle çalıştırınca POSTGRES_USER tanımlı olmaz, onu yalnızca imajın açılış betiği tanımlar.
  psql -v ON_ERROR_STOP=1 --quiet --username "${POSTGRES_USER:-postgres}" --dbname postgres \
    -v database="$database" -v role="${database}_app" -v password="$password" <<'SQL'
SELECT format('CREATE ROLE %I', :'role')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'role') \gexec
ALTER ROLE :"role" LOGIN PASSWORD :'password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT CONNECT ON DATABASE :"database" TO :"role";
SQL
  echo "${database}_app hazır"
}

create_app_role account "$ACCOUNT_APP_DB_PASSWORD"
create_app_role chat "$CHAT_APP_DB_PASSWORD"
create_app_role model "$MODEL_APP_DB_PASSWORD"
create_app_role billing "$BILLING_APP_DB_PASSWORD"
create_app_role usage "$USAGE_APP_DB_PASSWORD"
create_app_role media_jobs "$MEDIA_JOBS_APP_DB_PASSWORD"
