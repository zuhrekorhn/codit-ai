#!/bin/sh
# Dosya deposunun (SeaweedFS) açılış betiği. Kararlar: docs/adr/0016-dosya-deposu.md.
#
# Her açılışta iki dosya yazar, sonra imajın kendi açılış betiğine geçer:
# - /run/seaweedfs/s3.json: tek S3 kimliği media-jobs. Yalnızca media-files bucket'ında okuma,
#   yazma ve listeleme yetkisi var. Admin kimliği yok.
# - /etc/seaweedfs/security.toml: filer ve volume'un HTTP yolunu koruyan rastgele JWT anahtarları.
#   Anahtarlar her açılışta değişir, hiçbir yere yazılmaz.
# - /run/seaweedfs/healthcheck.curl: sağlık kontrolünün imzalı isteği için curl ayarı.
#   Anahtar böylece komut satırına girmez.
#
# İki dosyanın sahibi de seaweed kullanıcısıdır. SeaweedFS okuyamadığı security.toml'u sessizce
# atlayıp JWT'siz açılıyor. Bu yüzden betik dosyaları o kullanıcı olarak okumayı dener,
# okuyamazsa depo açılmaz.
#
# Bu betik anahtarları hiçbir zaman ekrana yazmaz. set -x eklemeyin.
set -eu
umask 077

check_key() {
  name="$1"
  value="$2"
  case "$value" in
  *[!A-Za-z0-9]*) valid=no ;;
  *) valid=yes ;;
  esac
  if [ "$valid" = no ] || [ "${#value}" -lt 20 ]; then
    echo "Hata: MEDIA_JOBS_$name en az 20 karakter olmalı ve yalnızca harf ile rakam içermeli." >&2
    echo "Üretmek için: uv run python -c \"import secrets; print(secrets.token_hex(24))\"" >&2
    exit 1
  fi
}

check_key STORAGE_ACCESS_KEY "${STORAGE_ACCESS_KEY:-}"
check_key STORAGE_SECRET_KEY "${STORAGE_SECRET_KEY:-}"

random_key() {
  od -An -tx1 -N32 /dev/urandom | tr -d ' \n'
}

mkdir -p /run/seaweedfs
cat >/run/seaweedfs/s3.json <<EOF
{
  "identities": [
    {
      "name": "media-jobs",
      "credentials": [{ "accessKey": "$STORAGE_ACCESS_KEY", "secretKey": "$STORAGE_SECRET_KEY" }],
      "actions": ["Read:media-files", "Write:media-files", "List:media-files"]
    }
  ]
}
EOF

cat >/run/seaweedfs/healthcheck.curl <<EOF
aws-sigv4 = "aws:amz:us-east-1:s3"
user = "$STORAGE_ACCESS_KEY:$STORAGE_SECRET_KEY"
EOF

cat >/etc/seaweedfs/security.toml <<EOF
[jwt.signing]
key = "$(random_key)"

[jwt.signing.read]
key = "$(random_key)"

[jwt.filer_signing]
key = "$(random_key)"

[jwt.filer_signing.read]
key = "$(random_key)"
EOF

chown -R seaweed:seaweed /run/seaweedfs /etc/seaweedfs/security.toml
chmod 700 /run/seaweedfs
chmod 600 /run/seaweedfs/s3.json /run/seaweedfs/healthcheck.curl /etc/seaweedfs/security.toml

for file in /run/seaweedfs/s3.json /etc/seaweedfs/security.toml; do
  if ! su-exec seaweed test -r "$file"; then
    echo "Hata: seaweed kullanıcısı $file dosyasını okuyamıyor, depo açılmıyor." >&2
    exit 1
  fi
done

unset STORAGE_ACCESS_KEY STORAGE_SECRET_KEY
exec /entrypoint.sh "$@"
