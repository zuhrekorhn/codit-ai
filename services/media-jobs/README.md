# media-jobs servisi

Durum: veritabanı tasarımı hazır ([SCHEMA.md](SCHEMA.md)), kodunu Faz 8'de yazacağım.

## Sorumluluk
Görsel ve video işleri, sağlayıcı adaptörleri (fal.ai; LiteLLM üzerinden görsel modelleri), durum takibi, dosyaların kaydı ve şifrelenmesi (S3 uyumlu depo, ADR 0016).

## Sahip olduğu veri
işler, dosya kayıtları (dosyaların kendisi depoda, şifreli). Ayrıntılar: [SCHEMA.md](SCHEMA.md)

## Yayınladığı olaylar
media.completed, media.failed

## Dinlediği olaylar
user.deleted

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.
