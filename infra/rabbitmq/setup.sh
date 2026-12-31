#!/bin/bash
# RabbitMQ'yu kurar: önce her servisin kullanıcısını açar, sonra düzeni yükler (kuyruklar,
# bağlantılar, policy'ler ve kullanıcıların izinleri). Compose'daki rabbitmq-setup adımı çalıştırır.
# Tekrar çalıştırmak zararsızdır, parolaları .env'deki değerlere getirir. Yedekten dönünce
# RabbitMQ boş açılır, o zaman da bu adım her şeyi baştan kurar.
# Sıra önemli: RabbitMQ, olmayan bir kullanıcıya izin veren düzeni yüklemez.
set -euo pipefail

# Parola = ile yazılır. Ayrı yazılsaydı - ile başlayan bir parola seçenek sanılırdı.
admin() {
  rabbitmqadmin --non-interactive --host rabbitmq --username codit \
    --password="$RABBITMQADMIN_PASSWORD" "$@"
}

# Etiket (tag) verilmediği için bu kullanıcılar yönetim ekranına giremez.
create_user() {
  admin users declare --name "$1" --password="$2"
  echo "$1 hazır"
}

create_user account "$ACCOUNT_RABBITMQ_PASSWORD"
create_user chat "$CHAT_RABBITMQ_PASSWORD"
create_user model "$MODEL_RABBITMQ_PASSWORD"
create_user billing "$BILLING_RABBITMQ_PASSWORD"
create_user usage "$USAGE_RABBITMQ_PASSWORD"
create_user media-jobs "$MEDIA_JOBS_RABBITMQ_PASSWORD"

admin definitions import --file /etc/rabbitmq/definitions.json
echo "düzen yüklendi"
